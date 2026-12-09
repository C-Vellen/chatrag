"""
sources/services.py

Logique métier de l'app `sources`. Seul endroit où les `CorpusDocument` sont créés
et mis à jour à partir de ce que renvoient les connecteurs.

Appelé par :
  - ingest_admin/views.py (via les tâches Celery) ;
  - sources/tasks.py ;
  - la commande `sync_sources`.

Hypothèses sur `ingest.models.CorpusDocument` (champs utilisés ici) :
  source, external_id, title, doc_type, category, source_url, source_file,
  metadata, access_level, chunks_status, remote_state, script_status, script_edited,
  remote_hash, content_hash, remote_updated_at
  + enums CorpusDocument.ChunksStatus (NONE, IN_PROGRESS, READY, ERROR),
    CorpusDocument.RemoteState (UP_TO_DATE, MODIFIED, REMOVED),
    CorpusDocument.ScriptStatus (NONE, WIP, READY, ERROR).
Hypothèses sur `ingest.models.Source` : champs last_sync_at, last_sync_status,
last_sync_error en plus de ceux déjà décrits.
"""
import json
import logging
import uuid
from pathlib import Path

from django.core.files import File
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from ingest.models import Collection, Source,  CorpusDocument
from ingest.doctypes import DocTypeSpec
from ingest.services import claim
from ingest.schemas import IngestBatch
from sources.exceptions import DocumentNotFound, ExtractionError, SourceError
from sources.registry import get_connector_class, get_extractor_class
from sources.schemas import FetchedMaterial, RemoteDocument, ScriptReport, SyncReport
from sources.utils import compute_hash, normalize_segments, segments_to_data

logger = logging.getLogger(__name__)

# Champs réécrits en base lors d'une mise à jour (bulk_update).
# Jamais : script, script_edited, chunks_status, content_hash.
# (Le script d'un document n'est écrit que s'il arrive de la source : voir SCRIPT_FIELDS.)
UPDATABLE_FIELDS = [
    "title", "category", "source_url", "metadata", "access_level",
    "remote_hash", "remote_updated_at", "remote_state", "script_status",
]
# Champs écrits quand un script arrive avec le catalogue (voir `_apply_remote_script`).
SCRIPT_FIELDS = [
    "script", "script_raw", "script_hash", "script_status", "script_edited",
    "last_error", "metadata", "current_hash", "remote_state",
]

# ----------------------------------------------------------------------
# Collection
# ----------------------------------------------------------------------
collection = Collection.get_active()


# ----------------------------------------------------------------------
# Connecteurs
# ----------------------------------------------------------------------
def get_connector(source: Source):
    """Instancie le connecteur d'une source (classe retrouvée via le registre)."""
    cls = get_connector_class(source.connector_type)
    return cls(source)

# def get_extractor(doc_type: DocTypeSpec):
#     """Instancie l'extracteur d'un doc_type (classe retrouvée via le registre)."""
#     cls = get_extractor_class(doc_type.key)
#     return cls(doc_type)



def get_manual_source() -> Source:
    """Source « imports manuels » (formulaire rempli par l'utilisateur."""
    return Source.objects.get(connector_type="manual", is_active=True)

# ----------------------------------------------------------------------
# Création / mise à jour des CorpusDocument
# ----------------------------------------------------------------------
@transaction.atomic
def upsert_documents(
    source: Source, 
    remote_docs: RemoteDocument,
    update: bool = False,
    with_script: bool = False,  
    ) -> SyncReport:
    """
    Crée ou met à jour les `CorpusDocument` d'une source à partir de `RemoteDocument`.

    Clé d'identité : (source, external_id).
      - nouveau document      -> créé, chunks_status NONE, script_status NONE ;
      - contenu modifié       
        -> si update=False: on signale: remote_state passe à MODIFIED, pas de mdofication
        -> si update=True: document modifié (metadonnées), remote_state passe à UP_TO_DATE
        
        -> si remote_state n'a pas de script : 
            - si script_status = READY et remote_hash != current_hash: script_obso et chunks_obso passent à True
            - sinon : pas de changement
        -> si remote_state a un script : mise à jour du script. 
            - script_status passe à READY
            - current_hash prend la valeur de remote_hash
            - si chunks_status = READY et script_hash != content_hash: chunks_obso passent à True
    
      - droits d'accès changés-> access_level mis à jour (toujours, même si update==False) ;
      - réapparu à la source  -> remote_state remis à UP_TO_DATE ;
      - inchangé              -> rien n'est écrit.

    Ne touche JAMAIS au script corrigé à la main, au status d'ingestion ni à
    content_hash. Les documents absents de `remote_docs` ne sont pas traités
    ici (voir `mark_removed`).

    En cas de synchronisations concurrentes sur la même source, la contrainte
    d'unicité lève IntegrityError : la transaction est annulée, la tâche est
    à relancer.
    """
    report = SyncReport()
    logger.info(f"with_script={with_script} / update={update}")

    by_id: dict[str, RemoteDocument] = {}
    for rd in remote_docs:
        if rd.external_id in by_id:
            report.errors.append(f"Doublon dans le catalogue : {rd.external_id}")
            continue
        by_id[rd.external_id] = rd
        
    existing = {
        d.external_id: d
        for d in CorpusDocument.objects
        .filter(source=source, external_id__in=list(by_id))
        .defer("script", "script_raw")  # on ne récupère pas les champs volumineux "script" et "script_raw"
    }
    
    to_create, remote_updates, to_update, access_updates, script_updates = [], [], [], [], []
    for external_id, rd in by_id.items():
        doc = existing.get(external_id)
        if doc is None:
            new_doc = _new_document(source, collection, rd)
            to_create.append(new_doc)
            report.created.append(new_doc.id)
            if new_doc.script_status == CorpusDocument.ScriptStatus.READY:
                report.scripted.append(new_doc.id)
            continue
        #-----------
        access_changed = _apply_access_level(doc, rd, report)
        
        # si access_level est modifié -> c'est modifié quoiqu'il arrive
        if access_changed:
            access_updates.append(doc)
            report.access_changed.append(doc.id)
            
       # mise à jour du document 
        if update:
            changed = _apply_remote(doc, rd, report)
            script_changed = _apply_remote_script(doc, rd)        
            # si document modifié: ajout à la liste update des documents à mettre à jour
            if changed or script_changed:
                to_update.append(doc)
                report.updated.append(doc.id)
            # si non modifié: ajout à la liste dont seul le remote_state sera mis à jour       
            else:
                remote_updates.append(doc)
                report.unchanged.append(doc.id)
            # si le script est modifié: ajout à laliste de mise à jour des scripts
            if script_changed:
                script_updates.append(doc)
                report.scripted.append(doc.id)
        # pas de mise à jour, on signale que la source a été modifiée
        else:
            # si document modifié:
            if _content_changed(doc, rd):
                doc.remote_state = doc.RemoteState.MODIFIED
                remote_updates.append(doc)
                report.updated.append(doc.id)          
            else:
                report.unchanged.append(doc.id)

    
    if to_create:
        CorpusDocument.objects.bulk_create(to_create, batch_size=500)
    if to_update:
        CorpusDocument.objects.bulk_update(to_update, UPDATABLE_FIELDS, batch_size=500)
    if remote_updates:
        CorpusDocument.objects.bulk_update(remote_updates, ["remote_state"], batch_size=500)
    if access_updates:
        CorpusDocument.objects.bulk_update(access_updates, ["access_level"], batch_size=500)
    if script_updates:
        CorpusDocument.objects.bulk_update(script_updates, SCRIPT_FIELDS, batch_size=100)
        
    # # test de récupération des scripts
    # if doc.script_status in [doc.ScriptStatus.NONE, doc.ScriptStatus.ERROR]:
    #     pass
            
    logger.info(f"\n\tto_create:{to_create}\n\tremote_updates: {remote_updates}\n\tto_updates:{to_update}\n\taccess_updates:{access_updates}\n\tscript_updates:{script_updates}")
    logger.info(report.display())
                
    return report


def _new_document(source: Source, collection: Collection, rd: RemoteDocument) -> CorpusDocument:
    
    # enregistrement d'un fichier uploadé:
    # uploaded_file=None
    # if rd.file_path and not rd.source_url:
    #     file_path = Path(rd.file_path)
    #     with file_path.open('rb') as f:
    #         uploaded_file = File(f, name=file_path.name)
            
    doc = CorpusDocument(
        source=source,
        collection=collection,
        external_id=rd.external_id,
        title=rd.title,
        doc_type=rd.doc_type,
        category=rd.category,
        source_url=rd.source_url,
        metadata=rd.metadata,
        access_level=rd.access_level,
        remote_hash=rd.remote_hash, # source distante
        current_hash="",# hash du doc qui sert à scripter
        remote_updated_at=rd.remote_updated_at,
        chunks_status=CorpusDocument.ChunksStatus.NONE,
        remote_state=CorpusDocument.RemoteState.UP_TO_DATE,
        script_status=CorpusDocument.ScriptStatus.NONE,
        # source_file=uploaded_file,
    )
    if rd.script:                    # script fourni avec le document : READY d'emblée
        try:
            _set_script(doc, *_script_payload(rd.script))
        except ExtractionError:
            pass                     # script vide : le script_status reste à NONE
    return doc

def _apply_remote_script(doc: CorpusDocument, rd: RemoteDocument) -> bool:
    """
    Script fourni par la source pour un document déjà connu. Renvoie True s'il a été écrit.
    Jamais par-dessus une correction manuelle, ni pendant qu'un worker produit le script.
    """
    if not rd.script or doc.script_edited:
        return False
    if doc.script_status == CorpusDocument.ScriptStatus.IN_PROGRESS:
        return False
    try:
        segments, data, digest = _script_payload(rd.script)
    except ExtractionError:
        return False                 # script vide : on laisse l'état actuel
    if doc.script_status == CorpusDocument.ScriptStatus.READY and doc.script_hash == digest:
        return False                 # même texte : rien à réécrire
    _set_script(doc, segments, data, digest)
    return True


def _content_changed(doc: CorpusDocument, rd: RemoteDocument) -> bool:
    """Le contenu distant a-t-il changé depuis la dernière synchro ?"""
    has_been_updated = False
    if rd.remote_updated_at and doc.remote_updated_at:
        has_been_updated = rd.remote_updated_at > doc.remote_updated_at
        
    content_changed = [
        rd.remote_hash != doc.remote_hash,
        # has_been_updated,
        doc.title != rd.title,
        doc.category != rd.category,
        doc.source_url != rd.source_url
    ]
    return any(content_changed)


def _apply_access_level(doc: CorpusDocument, rd: RemoteDocument, report: SyncReport) -> bool:
    """Applique l'access level `rd` sur `doc` en mémoire. Renvoie True si changé."""
    access_changed = False

    # 1. Droits d'accès : toujours synchronisés, ils peuvent évoluer sans que le
    #    contenu change. Les métadonnées des chunks devront suivre (côté ingest).
    if doc.access_level != rd.access_level:
        doc.access_level = rd.access_level
        report.access_changed.append(doc.pk)
        access_changed = True
    return access_changed


def _apply_remote(doc: CorpusDocument, rd: RemoteDocument, report: SyncReport) -> bool:
    """Applique `rd` sur `doc` en mémoire. Renvoie True si quelque chose a changé."""
    changed = False

    # 2. Document revenu dans le catalogue après avoir disparu.
    if doc.remote_state == CorpusDocument.RemoteState.REMOVED:
        doc.remote_state = CorpusDocument.RemoteState.UP_TO_DATE
        changed = True

    # 3. Contenu modifié à la source.
    if _content_changed(doc, rd):
        doc.title = rd.title
        doc.category = rd.category
        doc.source_url = rd.source_url
        
        # Fusion : les valeurs déjà calculées (durée, nombre de pages) survivent:
        doc.metadata = {**(doc.metadata or {}), **rd.metadata}

        doc.remote_hash = rd.remote_hash
        doc.remote_updated_at = rd.remote_updated_at

        changed = True
    doc.remote_state = doc.RemoteState.UP_TO_DATE
    return changed


def mark_removed(source: Source, seen_ids) -> list[CorpusDocument]:
    """
    Marque « introuvable à la source » les documents absents du catalogue.
    Enregistre les docs dont la source a été supprimée en "remote_state = REMOVED"
    Renvoie la liste des documents concernés
    """
    removed_remote_temp = CorpusDocument.objects.filter(source=source).exclude(external_id__in=list(seen_ids)).exclude(remote_state=CorpusDocument.RemoteState.REMOVED)
    removed_remote_docs = list(removed_remote_temp)
    removed_remote_temp.update(remote_state=CorpusDocument.RemoteState.REMOVED)
    logger.info(f"removed_remote_docs= {removed_remote_docs}")
    logger.info(f"removed_remote_temp= {removed_remote_temp}")
    return removed_remote_docs

# ----------------------------------------------------------------------
# Synchronisation du catalogue
# ----------------------------------------------------------------------
def update_source(
    source: Source,
    update: bool = False, 
    with_script: bool = False
    ) -> SyncReport:
    """
    Interroge le catalogue de la source et met à jour les `CorpusDocument`.

    - `update=False` : seulement ce qui a changé depuis `source.last_sync_at`
      (si le connecteur le permet) ; pas de détection des documents disparus.
    - `update=True`, ou première synchro : catalogue complet + détection des
      documents disparus.
    Lance le script dans la foulée selon la configuration de la source :
        source.config = {"script_from_source": true/false}
    Ne lance aucune ingestion.
    """
    if not source.is_active:
        raise SourceError(f"La source '{source}' est désactivée.")

    connector = get_connector(source)
    if not connector.has_catalog:
        return SyncReport()
    
    logger.info(f"Synchro source:{source}, connector:{connector}")
    started = timezone.now()
    # since = None if (update or source.last_sync_at is None) else source.last_sync_at
    try:
        # list() : le listing doit être complet avant de toucher à la base.
        # possibilité de ne faire la recherche que depuis une date de dernière synchro
        # remote_doc retourne le script si with_script=True et la source fournit le script
        remote_docs = list(connector.list_documents(with_script))
        report = upsert_documents(source, remote_docs, update, with_script)
        logger.info(f"1/ {report.display()}")
        
        # mise à jour des fichiers file_path
        for rd in remote_docs:
            doc = CorpusDocument.objects.get(source=source, external_id=rd.external_id)
            if rd.file_path and not doc.source_file:
                _keep_original(doc, FetchedMaterial(file_path=rd.file_path))
        # if since is None:
        # détection des documents disparus de la source
        logger.info(f"created= {report.created}")
        logger.info(f"removed= {report.removed}")
        report.removed.extend([doc.id for doc in mark_removed(source, [rd.external_id for rd in remote_docs])])
        logger.info(report.removed)
    except Exception as exc:
        source.last_sync_status = "ERROR"
        source.last_sync_error = str(exc)[:2000]
        source.save(update_fields=["last_sync_status", "last_sync_error"])
        raise

    # Date de DÉBUT de synchro : un document modifié pendant la synchro
    # sera repris à la suivante.
    source.last_sync_at = started
    source.last_sync_status = "OK"
    source.last_sync_error = ""
    logger.info("màj source")
    source.save(update_fields=["last_sync_at", "last_sync_status", "last_sync_error"])
    logger.info(report)
    logger.info(f"2/ {report.display()}")
    # logger.info(report.display())
    report.success = True
    return report

# ----------------------------------------------------------------------
# Import manuel
# ----------------------------------------------------------------------
@transaction.atomic
def add_manual_document(
    source: Source,
    *,
    uploaded_file=None,
    url: str = "",
    title: str = "",
    category: str = "",
    access_level: str | None = None,
    update: bool = False,
    with_script: bool = False,  
    ) -> CorpusDocument:
    """
    Crée un `CorpusDocument` depuis le formulaire (fichier téléversé OU URL).
    `source` : la source « imports manuels » du client (`get_manual_source`).

    La validation métier (extension, taille, signature PDF, URL autorisée)
    est faite par `ManualImportConnector.describe_input`, qui lève
    `ValidationError`, à afficher dans le formulaire.
    """
    connector = get_connector(source)
    if not hasattr(connector, "describe_input"):
        raise SourceError(f"La source '{source}' n'accepte pas les imports manuels.")

    remote = connector.describe_input(
        uploaded_file=uploaded_file, url=url, title=title,
        category=category, access_level=access_level, with_script=with_script
    )
    logger.info(f"remote: {remote}")

    try:
        upsert_documents(source, [remote], update, with_script)
        document = CorpusDocument.objects.get(source=source, external_id=remote.external_id)

        # Conserve le fichier d'origine, au cas où il ne serait plus disponible.
        if uploaded_file and not document.source_file:
            document.source_file.save(uploaded_file.name, uploaded_file, save=True)
        elif remote.file_path and not document.source_file:
            _keep_original(document, FetchedMaterial(file_path=remote.file_path))
    finally:
        if remote.file_path:                                 # fichier temporaire du connecteur
            Path(remote.file_path).unlink(missing_ok=True)
            
    # retourne report, document -> et report.unchanged = 1 si le doc manuel était déjà chargé        
    
    return document


# ----------------------------------------------------------------------
# Scripts (texte extrait, transcription)
# ----------------------------------------------------------------------
def script_documents(documents, *, force=False, overwrite_edited=False) -> ScriptReport:
    """
    Obtient le script de plusieurs documents. Un échec n'arrête pas le lot :
    il est enregistré sur le document (script_status ERROR, last_error) et
    listé dans `report.failed`.
    """
    report = ScriptReport()
    for doc in documents:
        try:
            produced = script_document(
                doc, force=force, overwrite_edited=overwrite_edited
            )
        except Exception as exc:  # déjà enregistrée sur le document
            report.failed[doc.pk] = str(exc)
            continue
        (report.done if produced else report.skipped).append(doc.pk)
    return report


def script_document(doc: CorpusDocument, *, force=False, overwrite_edited=False, claimed=False) -> bool:
    """
    Obtient le script d'UN document. Renvoie True si un script a été produit,
    False si le document a été ignoré (script déjà prêt, corrigé à la main,
    ou déjà en cours de traitement par un autre worker).

    `claimed=True` : l'appelant a déjà réservé le document (`claim_scripts` l'a passé à WIP,
    comme le fait la tâche Celery) ; on ne le réserve pas une seconde fois.

    En cas d'échec : marque le document en erreur puis relève l'exception
    (une tâche Celery peut ainsi la réessayer, ex. RemoteUnavailable).

    Enchaînement :
      1. connecteur.fetch(doc)            -> matière brute (spécifique client)
      2. script fourni par le client ?    -> on l'utilise
         sinon extracteur du doc_type     -> extraction générique (avec si disponible un fichier enregistré)
      3. conservation du fichier d'origine, puis save_script().
    """
    # Une correction manuelle n'est jamais écrasée sans demande explicite.
    if doc.script_edited and not overwrite_edited:
        return False
    if not claimed and not _claim_script(doc, force):
        return False

    doc.refresh_from_db()
    material = None
    logger.info(f"source.config:{doc.source.config}")
    
    try:
        logger.info(f"doc.source: {doc.source}")
        material = get_connector(doc.source).fetch(doc)
        logger.info(material)
        _keep_original(doc, material)

        if material.script:
            # la source fournit le script:
            segments = material.script
        else:
            # si la source ne fournit pas de script, on fait appel à l'extractor en lui transmettant
            # les infos dont on dispose, dans l'ordre:
            # 1/ le chemin du fichier fourni la la source: material.file_path 
            # 2/ le chemin qui a pu être enregistré en bd : doc.source_file (ex : cas d'un pdf téléchargé)
            # 3/ rien. Dans ce cas l'extractor devra faire appel à une api externe pour extraire le script (ex: video yt)
            # si ça ne suffit, le script ne pourra pas être extrait et apparaitra en erreur (script_status=ERROR)
            if not material.file_path and doc.source_file:
                    logger.info("utilisation de doc.source_file")
                    material.file_path = Path(doc.source_file.path)
            segments = get_extractor_class(doc.kind.key)().script_extractor(material)

        save_script(doc, segments)
        return True
    except DocumentNotFound as exc:
        CorpusDocument.objects.filter(pk=doc.pk).update(
            remote_state=CorpusDocument.RemoteState.REMOVED
        )
        mark_script_error(doc, exc)
        raise
    except Exception as exc:
        logger.exception(f"Échec du script du document {doc.pk}")
        mark_script_error(doc, exc)
        raise
    finally:
        _cleanup(material)


def _script_payload(segments):
    """Segments normalisés, leur forme JSON et l'empreinte du texte. Lève ExtractionError si vide."""
    segments = normalize_segments(segments)
    if not segments:
        raise ExtractionError("Aucun texte extrait du document.")
    data = segments_to_data(segments)
    digest = compute_hash(json.dumps(data, sort_keys=True, ensure_ascii=False))
    return segments, data, digest


def _set_script(doc: CorpusDocument, segments, data, digest, *, edited: bool = False) -> list[str]:
    """
    Applique un script au document EN MÉMOIRE (aucune écriture en base) et renvoie les champs
    modifiés. Commun à `save_script` (un document) et à `upsert_documents` (lot).
    """
    doc.script = data
    doc.script_hash = digest
    doc.script_status = CorpusDocument.ScriptStatus.READY
    doc.current_hash = doc.remote_hash
    doc.last_error = ""
    fields = ["script", "script_hash", "script_status", "current_hash", "last_error"]

    # Valeurs d'affichage déduites du script, si la source ne les a pas fournies :
    # `setdefault` ne remplace jamais une valeur donnée par la source.
    metadata = dict(doc.metadata or {})
    ends = [s.end for s in segments if s.end is not None]
    pages = [s.page for s in segments if s.page]
    if ends:
        metadata.setdefault("duration", round(max(ends)))
    if pages:
        metadata.setdefault("page_count", max(pages))
    if metadata != (doc.metadata or {}):
        doc.metadata = metadata
        fields.append("metadata")

    if edited:
        doc.script_edited = True
        fields.append("script_edited")
    else:
        doc.script_raw = data
        doc.script_edited = False
        # doc.remote_state = CorpusDocument.RemoteState.UP_TO_DATE
        fields += ["script_raw", "script_edited", "remote_state"]
    return fields


def save_script(doc: CorpusDocument, segments, *, edited: bool = False) -> CorpusDocument:
    """
    Enregistre le script d'un document.

    - `edited=False` (script obtenu automatiquement) : écrit `script_raw` (version
      brute, jamais modifiée ensuite) et `script`, remet `script_edited` à False.
    - `edited=True` (correction depuis l'interface) : écrit uniquement `script`,
      `script_raw` reste intact, `script_edited` passe à True.

    `script_hash` identifie la version du texte. Convention : `ingest` copie
    `script_hash` dans `content_hash` quand il ingère. Un document ingéré dont
    `script_hash != content_hash` est donc à réindexer.
    Cette fonction ne lance pas la réindexation.

    Elle complète aussi `doc.metadata` (durée d'une vidéo, nombre de pages) quand
    la source ne les a pas fournis.
    """
    segments, data, digest = _script_payload(segments)
    fields = _set_script(doc, segments, data, digest, edited=edited)
    doc.save(update_fields=fields)
    return doc


def mark_script_error(doc: CorpusDocument, error) -> None:
    """Enregistre l'échec de l'obtention du script (affiché dans l'interface)."""
    doc.script_status = CorpusDocument.ScriptStatus.ERROR
    doc.last_error = f"Script : {error}"[:2000]
    doc.save(update_fields=["script_status", "last_error"])


def _claim_script(doc: CorpusDocument, force: bool) -> bool:
    """
    Passage atomique à WIP. Renvoie False si le script est déjà en cours
    (autre worker, double clic) ou déjà prêt (sauf `force`).
    Un document resté en WIP (worker interrompu) est repris par une tâche de
    nettoyage périodique, pas ici.
    """
    qs = CorpusDocument.objects.filter(pk=doc.pk).exclude(
        script_status=CorpusDocument.ScriptStatus.IN_PROGRESS
    )
    if not force:
        qs = qs.exclude(script_status=CorpusDocument.ScriptStatus.READY)
    return qs.update(script_status=CorpusDocument.ScriptStatus.IN_PROGRESS) == 1


def claim_scripts(doc_ids) -> IngestBatch:
    """
    Sélection de documents à scripter (lancement direct). Réserve ceux qui en ont besoin :
      - script prêt, ou corrigé à la main    -> rien à faire        (skipped_ready)
      - déjà en cours                        -> ignoré              (skipped_running)
      - script absent (NONE) ou en erreur    -> passé à WIP, à lancer (queued)
    La réservation est atomique : deux clics ou deux administrateurs ne lancent pas deux fois le
    même document. Chaque document de `queued` doit ensuite être traité par
    `script_document(doc, claimed=True)` (tâche Celery `ingest_admin.script_document`).
    """
    batch, remains  = claim(doc_ids)
    batch.skipped_ready.extend(remains)
    batch.ingest_queued = []
    return batch


def _keep_original(doc: CorpusDocument, material) -> None:
    """
    Conserve le fichier d'origine dans `source_file`, au cas où il ne serait
    plus disponible à la source. Sans effet pour une vidéo (pas de fichier)
    ou si un fichier est déjà conservé.
    """
    path = Path(material.file_path) if material.file_path else None
    if doc.source_file or path is None or not path.exists():
        return
    name = f"{slugify(doc.title)[:80] or 'document'}{path.suffix}"
    with path.open("rb") as fh:
        doc.source_file.save(name, File(fh), save=False)
    doc.save(update_fields=["source_file"])


def keep_original(doc: CorpusDocument) -> bool:
    """
    Récupère et conserve le fichier d'origine d'un document qui n'en a pas (import par URL ajouté
    sans téléchargement, ancien document, source externe). Renvoie True si un fichier a été conservé.
    Passe par `fetch` du connecteur du document : une URL est téléchargée, une API interrogée.
    Sans effet pour un type sans fichier (vidéo) ou un document qui a déjà le sien.
    """
    if doc.source_file or not doc.kind.has_file:
        return False
    material = None
    try:
        material = get_connector(doc.source).fetch(doc)
        _keep_original(doc, material)
        return bool(doc.source_file)
    finally:
        _cleanup(material)


def _cleanup(material) -> None:
    """Supprime le fichier temporaire créé par le connecteur, le cas échéant."""
    if material is not None and material.file_path and material.metadata.get("temporary"):
        Path(material.file_path).unlink(missing_ok=True)

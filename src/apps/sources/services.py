"""
sources/services.py

Logique métier de l'app `sources`. Seul endroit où les `DocumentRef` sont créés
et mis à jour à partir de ce que renvoient les connecteurs.

Appelé par :
  - ingest_admin/views.py (via les tâches Celery) ;
  - sources/tasks.py ;
  - la commande `sync_sources`.

Hypothèses sur `ingest.models.DocumentRef` (champs utilisés ici) :
  source, external_id, title, doc_type, category, source_url, source_file,
  metadata, access_level, status, remote_state, script_status, script_edited,
  remote_hash, content_hash, remote_updated_at
  + enums DocumentRef.Status (NEW, IN_PROGRESS, INGESTED, ERROR),
    DocumentRef.RemoteState (UP_TO_DATE, MODIFIED, REMOVED),
    DocumentRef.ScriptStatus (NONE, WIP, READY, ERROR).
Hypothèses sur `ingest.models.Source` : champs last_sync_at, last_sync_status,
last_sync_error en plus de ceux déjà décrits.
"""
import logging

from django.db import transaction
from django.utils import timezone

from ingest.models import DocumentRef, Source
from sources.exceptions import SourceError
from sources.registry import get_connector_class
from sources.schemas import RemoteDocument, SyncReport

logger = logging.getLogger(__name__)

# Champs réécrits en base lors d'une mise à jour (bulk_update).
# Jamais : script, script_edited, status, content_hash.
UPDATABLE_FIELDS = [
    "title", "category", "source_url", "metadata", "access_level",
    "remote_hash", "remote_updated_at", "remote_state", "script_status",
]


# ----------------------------------------------------------------------
# Connecteurs
# ----------------------------------------------------------------------
def get_connector(source: Source):
    """Instancie le connecteur d'une source (classe retrouvée via le registre)."""
    cls = get_connector_class(source.connector_type)
    return cls(source)


def get_manual_source(client: str) -> Source:
    """Source « imports manuels » d'un client (créée par fixture ou migration de données)."""
    return Source.objects.get(client=client, connector_type="manual", is_active=True)


# ----------------------------------------------------------------------
# Création / mise à jour des DocumentRef
# ----------------------------------------------------------------------
@transaction.atomic
def upsert_documents(source: Source, remote_docs) -> SyncReport:
    """
    Crée ou met à jour les `DocumentRef` d'une source à partir de `RemoteDocument`.

    Clé d'identité : (source, external_id).
      - nouveau document      -> créé, status NEW, script_status NONE ;
      - contenu modifié       -> métadonnées rafraîchies, remote_state MODIFIED
                                 si le document a déjà été ingéré ;
      - droits d'accès changés-> access_level mis à jour (toujours) ;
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

    by_id: dict[str, RemoteDocument] = {}
    for rd in remote_docs:
        if rd.external_id in by_id:
            report.errors.append(f"Doublon dans le catalogue : {rd.external_id}")
            continue
        by_id[rd.external_id] = rd

    existing = {
        d.external_id: d
        for d in DocumentRef.objects.filter(source=source, external_id__in=list(by_id))
    }

    to_create, to_update = [], []
    for external_id, rd in by_id.items():
        doc = existing.get(external_id)
        if doc is None:
            to_create.append(_new_document(source, rd))
            report.created += 1
        elif _apply_remote(doc, rd, report):
            to_update.append(doc)
            report.updated += 1
        else:
            report.unchanged += 1

    if to_create:
        DocumentRef.objects.bulk_create(to_create, batch_size=500)
    if to_update:
        DocumentRef.objects.bulk_update(to_update, UPDATABLE_FIELDS, batch_size=500)
    return report


def _new_document(source: Source, rd: RemoteDocument) -> DocumentRef:
    return DocumentRef(
        source=source,
        external_id=rd.external_id,
        title=rd.title,
        doc_type=rd.doc_type,
        category=rd.category,
        source_url=rd.source_url,
        metadata=rd.metadata,
        access_level=rd.access_level,
        remote_hash=rd.remote_hash,
        remote_updated_at=rd.remote_updated_at,
        status=DocumentRef.Status.NEW,
        remote_state=DocumentRef.RemoteState.UP_TO_DATE,
        script_status=DocumentRef.ScriptStatus.NONE,
    )


def _content_changed(doc: DocumentRef, rd: RemoteDocument) -> bool:
    """Le contenu distant a-t-il changé depuis la dernière synchro ?"""
    if rd.remote_hash:
        return rd.remote_hash != doc.remote_hash
    if rd.remote_updated_at and doc.remote_updated_at:
        return rd.remote_updated_at > doc.remote_updated_at
    return False  # rien ne permet de comparer (ex. URL manuelle) : on considère inchangé


def _apply_remote(doc: DocumentRef, rd: RemoteDocument, report: SyncReport) -> bool:
    """Applique `rd` sur `doc` en mémoire. Renvoie True si quelque chose a changé."""
    changed = False

    # 1. Droits d'accès : toujours synchronisés, ils peuvent évoluer sans que le
    #    contenu change. Les métadonnées des chunks devront suivre (côté ingest).
    if doc.access_level != rd.access_level:
        doc.access_level = rd.access_level
        report.access_changed.append(doc.pk)
        changed = True

    # 2. Document revenu dans le catalogue après avoir disparu.
    if doc.remote_state == DocumentRef.RemoteState.REMOVED:
        doc.remote_state = DocumentRef.RemoteState.UP_TO_DATE
        changed = True

    # 3. Contenu modifié à la source.
    if _content_changed(doc, rd):
        doc.title = rd.title
        doc.category = rd.category
        doc.source_url = rd.source_url
        doc.metadata = rd.metadata
        doc.remote_hash = rd.remote_hash
        doc.remote_updated_at = rd.remote_updated_at

        # Déjà ingéré, ou script corrigé à la main : on signale, l'admin décide.
        if doc.content_hash or doc.script_edited:
            doc.remote_state = DocumentRef.RemoteState.MODIFIED
        # Script récupéré automatiquement mais périmé : à récupérer de nouveau.
        if doc.script_status == DocumentRef.ScriptStatus.READY and not doc.script_edited:
            doc.script_status = DocumentRef.ScriptStatus.NONE
        changed = True

    return changed


def mark_removed(source: Source, seen_ids) -> int:
    """
    Marque « introuvable à la source » les documents absents du catalogue.
    À n'appeler qu'après un listing COMPLET (sans `since`).
    Les documents et leurs chunks restent en place : l'admin décide.
    """
    return (
        DocumentRef.objects.filter(source=source)
        .exclude(external_id__in=list(seen_ids))
        .exclude(remote_state=DocumentRef.RemoteState.REMOVED)
        .update(remote_state=DocumentRef.RemoteState.REMOVED)
    )


# ----------------------------------------------------------------------
# Synchronisation du catalogue
# ----------------------------------------------------------------------
def update_source(source: Source, *, full: bool = False) -> SyncReport:
    """
    Interroge le catalogue de la source et met à jour les `DocumentRef`.

    - `full=False` : seulement ce qui a changé depuis `source.last_sync_at`
      (si le connecteur le permet) ; pas de détection des documents disparus.
    - `full=True`, ou première synchro : catalogue complet + détection des
      documents disparus.
    Ne lance aucune ingestion.
    """
    if not source.is_active:
        raise SourceError(f"La source '{source}' est désactivée.")

    connector = get_connector(source)
    if not connector.has_catalog:
        return SyncReport()

    started = timezone.now()
    since = None if (full or source.last_sync_at is None) else source.last_sync_at
    try:
        # list() : le listing doit être complet avant de toucher à la base.
        remote_docs = list(connector.list_documents(since=since))
        report = upsert_documents(source, remote_docs)
        if since is None:
            report.removed = mark_removed(source, {rd.external_id for rd in remote_docs})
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
    source.save(update_fields=["last_sync_at", "last_sync_status", "last_sync_error"])
    logger.info("Synchro %s : %s", source, report)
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
) -> DocumentRef:
    """
    Crée un `DocumentRef` depuis le formulaire (fichier téléversé OU URL).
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
        category=category, access_level=access_level,
    )
    upsert_documents(source, [remote])
    document = DocumentRef.objects.get(source=source, external_id=remote.external_id)

    # Conserve le fichier d'origine, au cas où il ne serait plus disponible.
    if uploaded_file and not document.source_file:
        document.source_file.save(uploaded_file.name, uploaded_file, save=True)
    return document
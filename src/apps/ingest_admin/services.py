import logging
import uuid
from collections import Counter
from django.core.files.uploadedfile import UploadedFile
from django.core.exceptions import ObjectDoesNotExist

from ingest.models import CorpusDocument
from ingest.inspector import delete_chunks, delete_document
from ingest.exceptions import UnknownDocumentError, ProtectedDocumentError
from ingest_admin.tasks import script_document_task

from sources import services as sources_services
from sources.schemas import ScriptBatch
from sources.exceptions import SourceError

logger = logging.getLogger(__name__)

MAX_PROGRESS_IDS = 200

def add_manual_document(uri:str, file:UploadedFile) ->None:
    """
    Ajoute à la liste des documents un ou des docuemnts téléchargeable en local ou en distant
    Args:
        uri (str): URI d'un fichier ou d'un dossier de fichiers: 
            ex:     "file://path/to/directory/"
                    "file://path/to/file"
                    "https://example.com/path/to/file"
                    
        file (UploadedFile): fichier téléchargé
    """
    try:
        source = sources_services.get_manual_source()
    except ObjectDoesNotExist:
        raise SourceError("Aucune source d'imports manuels active n'est configurée.")

    # boucler de façon récursive sur l'uri si c'est un nom de dossier    
    print(f"---add_manual_documents--- : uri={uri} | file={file}")
    
    return sources_services.add_manual_document(
        source, 
        uploaded_file=file,   # file  ->  uploaded_file
        url=uri,              # uri   ->  url
    )
    

def sync_from_source(source_id:str, full: bool=False) ->None:
    """
    Synchronise les documents de la source avec les documents de CorpusDocument
   
    - full=False: synchro rapide: nouveaux documents 
        + documents modifés depuis la dernière synchro
    - full=True: synchro complète de tous les documents: nouveaux documents 
        + documents modifés + détection des documents disparus de la source 
    Lance le script dans la foulée selon la configuration de la source :
            source.config = {"script_on_add": true/false}
    Ne lance aucune ingestion.
    
    Args: 
        source: identifiant de la source de la base documentaire
        full: synchro rapide ou complète
    """
    print(f"---sync_from_source--- source_id={source_id}")
    
    
def add_script(doc_ids) -> ScriptBatch:
    """
    Scripte une sélection de documents (liste d'identifiants), sans attendre :
      - script déjà prêt (READY) ou corrigé à la main : rien à faire ;
      - déjà en cours (WIP) : ignoré ;
      - script absent (NONE) ou en erreur (ERR) : réservé (WIP) puis confié à Celery.
    Renvoie le bilan ; `batch.queued` donne les identifiants à suivre avec `script_progress`.
    """
    batch = sources_services.claim_scripts(doc_ids)
    for doc_id in list(batch.queued):
        try:
            result = script_document_task.delay(str(doc_id))
            batch.task_ids[doc_id] = result.id
            logger.info("Scriptage mis en file : document %s, tâche %s", doc_id, result.id)
        except Exception as exc:               # courtier (Redis...) indisponible
            logger.exception("Scriptage non mis en file : %s", doc_id)
            batch.queued.remove(doc_id)
            batch.enqueue_errors[doc_id] = str(exc)
            CorpusDocument.objects.filter(pk=doc_id).update(
                script_status=CorpusDocument.ScriptStatus.ERROR,
                last_error=f"Script : file d'attente indisponible ({exc})"[:2000],
            )
    return batch


def batch_summary(batch: ScriptBatch) -> str:
    """Phrase d'information sur le résultat de `add_script` (message Django ou réponse JSON)."""
    head = (f"Scriptage lancé pour {len(batch.queued)} document(s)" if batch.queued else "Rien à lancer")
    notes = []
    if batch.skipped_ready:
        notes.append(f"{len(batch.skipped_ready)} déjà prêt(s) ou corrigé(s) à la main")
    if batch.skipped_running:
        notes.append(f"{len(batch.skipped_running)} déjà en cours")
    if batch.missing or batch.invalid:
        notes.append(f"{len(batch.missing) + len(batch.invalid)} introuvable(s)")
    if batch.enqueue_errors:
        notes.append(f"{len(batch.enqueue_errors)} non lancé(s) : file d'attente indisponible")
    return head + (" (" + ", ".join(notes) + ")" if notes else "") + "."


def script_progress(doc_ids) -> dict:
    """
    Avancement du scriptage de ces documents, lu en base (survit à un rechargement de page ou à un
    redémarrage). `finished` devient vrai quand plus aucun document n'est en cours.
    """
    ids = []
    for raw in list(doc_ids)[:MAX_PROGRESS_IDS]:
        try:
            ids.append(raw if isinstance(raw, uuid.UUID) else uuid.UUID(str(raw)))
        except ValueError:
            continue

    rows = list(
        CorpusDocument.objects.filter(pk__in=ids).values_list("pk", "script_status", "last_error", "title")
    )
    counts = Counter(status for _, status, _ in rows)
    Status = CorpusDocument.ScriptStatus
    return {
        "total": len(rows),
        "ready": counts[Status.READY],
        "running": counts[Status.IN_PROGRESS],
        "error": counts[Status.ERROR],
        "none": counts[Status.NONE],
        "finished": counts[Status.IN_PROGRESS] == 0,
        "statuses": {str(pk): status for pk, status, _, _ in rows},       # pour mettre les lignes à jour
        "errors": {str(pk): message for pk, status, message in rows if status == Status.ERROR},
        "error_titles": {str(pk): title for pk, status, _, title in rows if status == Status.ERROR},
    }



def ingest_documents(doc_ids:list[uuid.UUID]) ->None:
    """
    Vérifie si le script des documents existe et sinon lance le scriptage + ingestion
    Vérifie si l'embedding des documents existe et sinon lance l'ingestion

    Args:
        doc_ids (list[uuid.UUID]): liste des ids des documents à ingérer
    """
    print("--- ingest_documents --- :", doc_ids)


def purge_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Purge les embeddings des documents sélectionnés, mais garde les documents
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """    
    success_delete_list = []
    unknown_delete_list = []
    
    for doc_id in doc_ids:
        nb = delete_chunks(doc_id)
        del_chunks_msg = f" -> {nb} chunks nettoyés" if nb != 0 else "aucun chunk trouvé."
        try:
            doc = CorpusDocument.objects.get(id=doc_id)
            doc.status = doc.Status.NEW
            title = doc.title
            doc.save()
            success_delete_list.append((title, nb,)) 
            # success_delete_list.append(f"Document \"{title[:20]}...\" : {del_chunks_msg}.")
        except CorpusDocument.DoesNotExist:
            # Le document est introuvable -> on nettoie les chunks:
            unknown_delete_list.append((doc_id ,nb,))
            # unknown_delete_list.append(str(e) + del_chunks_msg)
            
    return {
        "success": success_delete_list,
        "unknown": unknown_delete_list, 
    }

    
def delete_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Supprime les embeddings et les documents sélectionnés
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """   
    
    success_delete_list = []
    unknown_delete_list = []
    protected_delete_list = []
    
    for doc_id in doc_ids:
        try:
            title = delete_document(doc_id)
            nb = delete_chunks(doc_id)
            success_delete_list.append((title, nb,)) 
            # success_delete_list.append(f"Document \"{title[:20]}...\" supprimés avec succès + {nb} chunks supprimés.")
        except UnknownDocumentError as e:
            # Le document est introuvable -> on nettoie les chunks:
            nb = delete_chunks(doc_id)
            print("=======> e= ", e)
            unknown_delete_list.append((str(e) ,nb,))
            
            # del_chunks_msg = f" -> {nb} chunks nettoyés" if nb != 0 else " -> aucun chunk trouvé."
            # unknown_delete_list.append(str(e) + del_chunks_msg)
        except ProtectedDocumentError as e:
            protected_delete_list.append(str(e))
            
    return {
        "success": success_delete_list,
        "unknown": unknown_delete_list, 
        "protected": protected_delete_list 
    }
    
   
    
    
    

        
   
    
    
       
    
    
        
    
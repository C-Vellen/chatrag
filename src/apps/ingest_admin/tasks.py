"""
ingest_admin/tasks.py

Tâche Celery du scriptage et de l'ingestion : une tâche par document, pour qu'un échec ou une attente (limite de
l'API de transcription) n'arrête pas les autres. L'avancement se lit en base : `script_status` ou `chunks_status`
de chaque document (WIP -> READY ou ERR), voir `ingest_admin.services.task_progress` et 
`ingest_admin.services.ingest_progress`.

À router vers une file dédiée à faible concurrence si l'API de transcription limite les appels :
    CELERY_TASK_ROUTES = {"ingest_admin.script_document": {"queue": "scripts"}} /
                        {"ingest_admin.ingest_document": {"queue": "scripts"}}
    celery -A projet worker -Q scripts --concurrency=2
"""
import logging
from time import sleep

from celery import shared_task

from ingest.models import Source, CorpusDocument
from sources.exceptions import RemoteUnavailable
from sources.schemas import SyncReport
from sources.services import update_source, script_document
from ingest.services import ingest_document

logger = logging.getLogger(__name__)

RETRY_BASE_SECONDS = 30
RETRY_MAX_SECONDS = 600



@shared_task(bind=True, name="ingest_admin.sync_source", max_retries=3, acks_late=True)
def sync_source_task(self, source_id: str, update:bool=False, with_script:bool=False) -> SyncReport:
    """
    Synchronise une source
    Renvoie le rapport de synchronisation avec le nombre de documents nouveaux, modifiés, non modifés
    et les documents qui ont été supprimés dans la source.
    """
    try:
        source = Source.objects.get(pk=source_id)
        logger.info(f"source={source}")
    except Source.DoesNotExist:
        logger.info("Source missing")
        return SyncReport()

    try:
        report = update_source(source, update=update, with_script=with_script)
        logger.info(report.display())
    except RemoteUnavailable as exc:
        if self.request.retries < self.max_retries:
            countdown = min(RETRY_BASE_SECONDS * 2 ** self.request.retries, RETRY_MAX_SECONDS)
            raise self.retry(exc=exc, countdown=countdown)
        return SyncReport()
    except Exception:
        return SyncReport()
    
    return report


@shared_task(bind=True, name="ingest_admin.script_document", max_retries=3, acks_late=True)
def script_document_task(self, doc_id: str) -> str:
    """
    Obtient le script d'un document DÉJÀ RÉSERVÉ (`claim_scripts` l'a passé à WIP).

    Renvoie "done", "skipped", "error" ou "missing". Un échec est enregistré sur le document
    (script_status = ERR, last_error) par `script_document` ; seules les erreurs passagères
    (RemoteUnavailable : réseau, blocage temporaire) sont réessayées, avec un délai croissant.
    Pendant l'attente le document reste « en cours » (WIP) : l'interface n'affiche pas d'erreur.
    """
    try:
        doc = CorpusDocument.objects.get(pk=doc_id)
        logger.info(f"Document: {doc.id} - {doc.title}")
    except CorpusDocument.DoesNotExist:
        print("missing")
        return "missing"
       
    produced = script_doc(self, doc, claimed=True)
    if produced == "error":
        return "error"
    else:
        return "done" if produced else "skipped"


@shared_task(bind=True, name="ingest_admin.ingest_document", max_retries=3, acks_late=True)
def ingest_document_task(self, doc_id: str, to_script_before:bool=False) -> str:
    """
    Obtient les chunks d'un document DÉJÀ RÉSERVÉ (`claim_ingest` l'a passé à WIP).
    Va chercher le script avant si to_script_before est True, dans la même tâche Celery que 
    l'ingestion pour garder les 2 tâches séquentielles.

    Renvoie "done", "skipped", "error" ou "missing". Un échec est enregistré sur le document
    (script_status = ERR, last_error) par `script_document` ; seules les erreurs passagères
    (RemoteUnavailable : réseau, blocage temporaire) sont réessayées, avec un délai croissant.
    Pendant l'attente le document reste « en cours » (WIP) : l'interface n'affiche pas d'erreur.
    """   
    print("\ningest_admin.tasks.ingest_document_task =======================================")
    try:
        doc = CorpusDocument.objects.get(pk=doc_id)
        logger.info(f"Document: {doc.id} - {doc.title}")
    except CorpusDocument.DoesNotExist:
        print("missing")
        return "missing"
    # sleeptime = 5
    # print("--")
    # print(f"sleep time: {sleeptime}", doc.title)
    # sleep(sleeptime)
    scripted = False
    logger.info(f"1/ to_script_before:{to_script_before} | scripted: {scripted}")
    # if to_script_before:
    #     try:
    #         scripted = script_document(doc, claimed=True)
    #     except RemoteUnavailable as exc:
    #         if self.request.retries < self.max_retries:
    #             CorpusDocument.objects.filter(pk=doc.pk).update(
    #                 script_status=CorpusDocument.ScriptStatus.IN_PROGRESS
    #             )
    #             countdown = min(RETRY_BASE_SECONDS * 2 ** self.request.retries, RETRY_MAX_SECONDS)
    #             raise self.retry(exc=exc, countdown=countdown)
    #         return "error"
    #     except Exception:
    #         return "error"  
    scripted = script_doc(self, doc, claimed=True)
    if scripted == "error":
        return "error"
    
    logger.info(f"2/ to_script_before:{to_script_before} | scripted: {scripted}")
    logger.info(f"After script - doc.script_status: {doc.script_status}")

    if (to_script_before and scripted) or (not to_script_before):
    # if True:
        try:
            produced = ingest_document(doc, claimed=True)
        except Exception:
            return "error"         
        logger.info(f"After script - doc.chunks_status: {doc.chunks_status}")
        
        return "done" if produced else "skipped"
    return "error"


def script_doc(self, doc, claimed=False):
    try:
        produced = script_document(doc, claimed=True)
    except RemoteUnavailable as exc:
        if self.request.retries < self.max_retries:
            CorpusDocument.objects.filter(pk=doc.pk).update(
                script_status=CorpusDocument.ScriptStatus.IN_PROGRESS
            )
            countdown = min(RETRY_BASE_SECONDS * 2 ** self.request.retries, RETRY_MAX_SECONDS)
            raise self.retry(exc=exc, countdown=countdown)
        return "error"
    except Exception:
        return "error"  
    return produced
    
    
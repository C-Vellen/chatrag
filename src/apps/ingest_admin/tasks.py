"""
ingest_admin/tasks.py

Tâche Celery du scriptage : une tâche par document, pour qu'un échec ou une attente (limite de
l'API de transcription) n'arrête pas les autres. L'avancement se lit en base : `script_status`
de chaque document (WIP -> READY ou ERR), voir `ingest_admin.services.script_progress`.

À router vers une file dédiée à faible concurrence si l'API de transcription limite les appels :
    CELERY_TASK_ROUTES = {"ingest_admin.script_document": {"queue": "scripts"}}
    celery -A projet worker -Q scripts --concurrency=2
"""
import logging
from time import sleep

from celery import shared_task

from ingest.models import CorpusDocument
from sources.exceptions import RemoteUnavailable
from sources.services import script_document

logger = logging.getLogger(__name__)

RETRY_BASE_SECONDS = 30
RETRY_MAX_SECONDS = 600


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
        print("script_document_task: ", doc.title)
    except CorpusDocument.DoesNotExist:
        print("missing")
        return "missing"

    sleeptime = 5
    print("--")
    print(f"sleep time {sleeptime}:", doc.title)
    sleep(sleeptime)
    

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
        return "error"         # déjà consignée sur le document par script_document
    return "done" if produced else "skipped"


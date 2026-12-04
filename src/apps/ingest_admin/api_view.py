"""
ingest_admin/script_api.py  -  deux vues JSON pour le scriptage en arrière-plan.

À ajouter aux URL d'ingest_admin :
    path("scripts/add/", script_api.add_script_view, name="script-add"),
    path("scripts/progress/", script_api.script_progress_view, name="script-progress"),

Dans la vue de ton tableau de bord, le bouton « script » appelle simplement
`services.add_script(doc_ids)` au lieu de lancer le scriptage dans la requête.
"""
import logging
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from dataclasses import asdict

from docviewer.access import administrator_required
from ingest_admin.services import sync_from_source, add_script, ingest_documents, task_progress

logger = logging.getLogger(__name__)


@administrator_required
@require_POST
def sync_source_view(request):
    source_id = request.POST.get("source_id")
    raw_update = request.POST.get("update", "")
    update = raw_update in {"true", "1", "on", "yes"}
    raw_script = request.POST.get("script", "")
    with_script = raw_script in {"true", "1", "on", "yes"}
    logger.info(f"request.POST: source_id:{source_id} / update:{update} / with_script:{with_script}")
    
    payload = sync_from_source(source_id, update, with_script)
    # report = {str(k): v for k, v in asdict(payload.get("report")).items()}  # synchronisation report
    # batch = {str(k): v for k, v in asdict(payload.get("batch")).items()}    # batch pour scriptage (peut être vide)
    
    report = payload.get("report")
    batch = payload.get("batch")
        
    logger.info(report.display())
    logger.info(batch.display())
    
    summary_report = {
        "created": len(report.created),
        "updated": len(report.updated),
        "unchanged": len(report.unchanged),
        "removed": len(report.removed),
        "scripted": len(report.scripted),
        "access_changed": len(report.access_changed),
        "errors": len(report.errors),
        "success": report.success
        }
    
    return JsonResponse(summary_report | batch.to_dict())

@administrator_required
@require_POST
def add_script_view(request):
    logger.info(f"request.POST [ids]:{request.POST.getlist("doc_ids")}")
    batch = add_script(request.POST.getlist("doc_ids"))
    logger.info(batch.display())
    return batch.to_json()

@administrator_required
@require_POST
def ingest_documents_view(request):
    logger.info(f"request.POST [ids]:{request.POST.getlist("doc_ids")}")
    batch = ingest_documents(request.POST.getlist("doc_ids"))
    logger.info(batch.display())
    return batch.to_json()

@administrator_required
@require_GET
def task_progress_view(request):
    ids = [value for value in request.GET.get("ids", "").split(",") if value]
    # ids = [value for value in request.GET.get("doc_id", "").split(",") if value]
    progress_report = task_progress(ids)
    logger.info(f"Progression: \n\t{progress_display(progress_report)}")
    return JsonResponse(progress_report)


def progress_display(report):
    """Formater le rapport (valeurs tronquée)s pour affichage dans logs"""
    formated_report = []
    for k, v in report.items():
        if isinstance(v, dict):
            v = {str(kk)[:4]:str(vv) for kk, vv in v.items()}
        formated_report.append(f"{k}:{v}")
    return "\n\t".join(formated_report)
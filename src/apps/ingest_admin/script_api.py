"""
ingest_admin/script_api.py  -  deux vues JSON pour le scriptage en arrière-plan.

À ajouter aux URL d'ingest_admin :
    path("scripts/add/", script_api.add_script_view, name="script-add"),
    path("scripts/progress/", script_api.script_progress_view, name="script-progress"),

Dans la vue de ton tableau de bord, le bouton « script » appelle simplement
`services.add_script(doc_ids)` au lieu de lancer le scriptage dans la requête.
"""
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from docviewer.access import administrator_required
from ingest_admin.services import add_script, batch_summary, script_progress


@administrator_required
@require_POST
def add_script_view(request):
    print(">>> request.POST: ", request.POST.getlist("doc_ids"))
    batch = add_script(request.POST.getlist("doc_ids"))
    return JsonResponse({
        "summary": batch_summary(batch),
        "queued": [str(pk) for pk in batch.queued],
        "task_ids": {str(pk): task_id for pk, task_id in batch.task_ids.items()},
        "skipped_ready": [str(pk) for pk in batch.skipped_ready],
        "skipped_running": [str(pk) for pk in batch.skipped_running],
        "missing": [str(pk) for pk in batch.missing],
        "invalid": batch.invalid,
        "enqueue_errors": {str(pk): message for pk, message in batch.enqueue_errors.items()},
    })


@administrator_required
@require_GET
def script_progress_view(request):
    ids = [value for value in request.GET.get("ids", "").split(",") if value]
    # ids = [value for value in request.GET.get("doc_id", "").split(",") if value]
    print("in script_progress_view: ", ids)
    return JsonResponse(script_progress(ids))

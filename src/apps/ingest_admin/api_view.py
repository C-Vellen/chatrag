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
from ingest_admin.services import add_script, ingest_documents, task_progress


@administrator_required
@require_POST
def add_script_view(request):
    print("\n============ ingest_admin.api_view.add_script_view ===============")
    print(">>> request.POST: ", request.POST.getlist("doc_ids"))
    
    batch = add_script(request.POST.getlist("doc_ids"))
    batch.print_attrs()
    return batch.to_json()

@administrator_required
@require_POST
def ingest_documents_view(request):
    print("\n============ ingest_admin.api_view.ingest_documents_view ===============")
    print(">>> request.POST: ", request.POST.getlist("doc_ids"))
    batch = ingest_documents(request.POST.getlist("doc_ids"))
    batch.print_attrs()
    return batch.to_json()

@administrator_required
@require_GET
def task_progress_view(request):
    ids = [value for value in request.GET.get("ids", "").split(",") if value]
    # ids = [value for value in request.GET.get("doc_id", "").split(",") if value]
    print("in task_progress_view: ", ids)
    return JsonResponse(task_progress(ids))

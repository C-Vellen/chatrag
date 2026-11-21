from django.urls import path, re_path
from . import apps, script_api, views


app_name = apps.IngestAdminConfig.name

urlpatterns = [
    re_path(r"^list/$", views.documents_list, name="documents_list"),
    re_path(r"^dashboard/$", views.dashboard, name="dashboard"),
    # path("remove_document/<uuid:document_id>/", views.remove_document, name="remove_document"),
    path("delete_scripts/", views.delete_scripts, name="delete_scripts"),
    path("purge_docs/", views.purge_docs, name="purge_docs"),
    path("delete_docs/", views.delete_docs, name="delete_docs"),
    path("update_list/", views.update_list, name="update_list"),
    path("scripts/add/", script_api.add_script_view, name="script-add"),
    path("scripts/progress/", script_api.script_progress_view, name="script-progress"),
]

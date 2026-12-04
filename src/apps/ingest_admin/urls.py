from django.urls import path, re_path
from . import apps, api_view, views


app_name = apps.IngestAdminConfig.name

urlpatterns = [
    re_path(r"^list/$", views.documents_list, name="documents_list"),
    re_path(r"^dashboard/$", views.dashboard, name="dashboard"),
    path("delete_scripts/", views.delete_scripts, name="delete_scripts"),
    path("purge_docs/", views.purge_documents, name="purge_documents"),
    path("delete_docs/", views.delete_documents, name="delete_documents"),
    path("update_list/", views.update_list, name="update_list"),
    path("sync_source/", api_view.sync_source_view, name="sync_source"),
    path("add_scripts/", api_view.add_script_view, name="script-add"),
    path("ingestion/", api_view.ingest_documents_view, name="ingestion"),
    path("task_progress/", api_view.task_progress_view, name="task-progress"),
]

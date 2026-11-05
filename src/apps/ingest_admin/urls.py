from django.urls import path, re_path
from . import views
from . import apps


app_name = apps.IngestAdminConfig.name

urlpatterns = [
    re_path(r"^list/$", views.documents_list, name="documents_list"),
    re_path(r"^dashboard/$", views.dashboard, name="dashboard"),
    # path("remove_document/<uuid:document_id>/", views.remove_document, name="remove_document"),
    path("purge_docs/", views.purge_docs, name="purge_docs"),
    path("delete_docs/", views.delete_docs, name="delete_docs"),
    path("update_list/", views.update_list, name="update_list"),
]

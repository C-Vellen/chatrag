"""
docviewer/urls.py  -  à inclure dans les URL du projet :
    path("docviewer/", include("docviewer.urls")),
"""
from django.urls import path

from docviewer import views

app_name = "docviewer"

urlpatterns = [
    path("<uuid:pk>/file/", views.document_file, name="file"),
    path("<uuid:pk>/text/", views.document_text, name="text"),
    # path("read_chunks/<uuid:document_id>/", views.read_chunks, name="read_chunks"),
    path("<uuid:document_id>/chunks/", views.read_chunks, name="chunks"),
]

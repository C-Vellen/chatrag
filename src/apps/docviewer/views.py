"""
docviewer/views.py

Fichier d'origine et texte du script, servis avec contrôle d'accès.
Un document interdit répond 404 (et non 403) : on ne révèle pas son existence.
"""
from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_GET

from docviewer.access import can_view
from ingest.models import CorpusDocument
from ingest.inspector import list_chunks


def _visible_document(request, pk) -> CorpusDocument:
    document = get_object_or_404(CorpusDocument, pk=pk)
    if not can_view(request.user, document):
        raise Http404
    return document


def _harden(response):
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=300"   # jamais de cache partagé
    return response


@require_GET
def document_file(request, pk):
    """Fichier d'origine (PDF, txt, md), affiché dans le navigateur."""
    document = _visible_document(request, pk)
    if not document.source_file:
        raise Http404
    try:
        handle = document.source_file.open("rb")
    except FileNotFoundError:
        raise Http404
    return _harden(FileResponse(handle, filename=Path(document.source_file.name).name))


@require_GET
def document_text(request, pk):
    """Texte du script : la base des positions char_start / char_end des chunks."""
    document = _visible_document(request, pk)
    if not document.script:
        raise Http404
    return _harden(HttpResponse(document.script_text, content_type="text/plain; charset=utf-8"))


@require_GET
def read_script(request, document_id):
    """Texte complet du script """
    document = _visible_document(request, document_id)
    if not document.script:
        raise Http404
    full_script = " ".join([
        segment["text"] for segment in document.script
    ])
    context = {
        "doc":  document,
        "full_script": full_script
    }
    return render(request, "docviewer/script_viewer.html", context)
    


@require_GET
def read_chunks(request, document_id: str): 
    """Renvoie un html de tous les chunks du document sélectionné + surbrillance du chunk sélectionné"""
    
    try:
        chunk_index = int(request.GET.get("chunk", None))
    except ValueError:
        chunk_index = None
        
    document = get_object_or_404(CorpusDocument, id=document_id)
    chunks = list_chunks(str(document_id))
    
    context = {
        "doc":          document,
        "chunks":       [c["content"] for c in chunks],
        "chunk_index":  chunk_index
    } 
    return render(request, "docviewer/chunks_viewer.html", context)
  
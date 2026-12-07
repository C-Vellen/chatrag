"""
docviewer/templatetags/doc_extras.py

    {% load doc_extras %}
    data-viewer-data="{{ doc|viewer_json }}"                 document entier
    data-viewer-data="{{ c.document|viewer_json:c.position }}"  passage d'un chunk
    <a href="{{ doc|open_url:chunk.metadata }}">Source</a>
    {% reader_panels %}                                       panneaux des lecteurs
"""
import json
import uuid

from django import template
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.utils.safestring import mark_safe

from ingest import doctypes
from ingest.models import CorpusDocument

register = template.Library()


@register.filter
def viewer_json(doc, position=None):
    """
    Données du lecteur en JSON, pour un attribut data-*. L'échappement automatique
    protège les guillemets ; en JavaScript : JSON.parse(button.dataset.viewerData).
    """
    return json.dumps(doc.viewer_data(position), ensure_ascii=False)

@register.filter
def chunkviewer_json(result):
    """
        Données du lecteur en JSON, pour les chunks.
    """
    doc = CorpusDocument.objects.get(id=uuid.UUID(result.chunk.metadata.get("document_id")))
    doctype = doctypes.get(result.chunk.metadata.get("doc_type"))
    
    return json.dumps(doctype.chunkviewer_data(result.chunk), ensure_ascii=False)
    
    # position = {
    #     "index":            result.chunk.metadata.get("index"), 
    #     "start_index":      result.chunk.metadata.get("start_index"),
    #     "end_index":        result.chunk.metadata.get("end_index"),
    #     "page":             result.chunk.metadata.get("page"),
    #     "page_ratio_start": result.chunk.metadata.get("page_ratio_start"),
    #     "page_ratio_end":   result.chunk.metadata.get("page_ratio_end"),
    #     "start":       result.chunk.metadata.get("start_time"),
    #     "end":         result.chunk.metadata.get("end_time"),
    # }
    # position = None
    # return json.dumps(doc.viewer_data(position), ensure_ascii=False)

@register.filter
def open_url(doc, position=None):
    """Lien qui ouvre le document à la position d'un chunk (secondes ou page)."""
    return doc.open_url(position)


@register.simple_tag
def reader_panels():
    """
    Un panneau (masqué) par lecteur déclaré dans ingest/doctypes.py, plus le lecteur de
    repli. Un lecteur sans gabarit dédié (docviewer/readers/<clé>.html) utilise le repli.
    """
    parts = []
    for key in sorted({spec.viewer for spec in doctypes.all_types()} - {"default"}):
        try:
            parts.append(get_template(f"docviewer/readers/{key}.html").render({}))
        except TemplateDoesNotExist:
            continue
    parts.append(get_template("docviewer/readers/default.html").render({}))
    return mark_safe("".join(parts))   # chaque morceau vient de nos propres gabarits


@register.filter
def nb_chunks(doc:CorpusDocument) -> int|str|None:
    """Retourne la valeur à afficher dans le dashboard à la colonne "chunks"""
    if doc.chunks_status == CorpusDocument.ChunksStatus.READY:
        return doc.nb_chunks
    elif doc.chunks_status == CorpusDocument.ChunksStatus.NONE:
        return "-"
    return ""


@register.filter
def obso(doc:CorpusDocument) -> str|None:
    """Retourne ! ou "error" si les chunks sont obsolètes ou si erreur d'ingestion"""
    if doc.chunks_obso:
        return " !"
    elif doc.chunks_status == CorpusDocument.ChunksStatus.ERROR:
        return "error"
    return ""


@register.filter
def in_progress(doc:CorpusDocument) -> str|None:
    """Retourne l'icone bouncing-points si ingestion en cours"""
    if doc.chunks_status == CorpusDocument.ChunksStatus.IN_PROGRESS:
        return "/static/docviewer/icons/bouncing_points.svg"
    else:
        return ""


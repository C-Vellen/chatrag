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
import logging

from django import template
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.utils.safestring import mark_safe

from ingest import doctypes
from ingest.models import CorpusDocument

register = template.Library()
logger = logging.getLogger(__name__)


@register.filter
def viewer_json(doc, position=None):
    """
    Données du lecteur en JSON, pour un attribut data-*. L'échappement automatique
    protège les guillemets ; en JavaScript : JSON.parse(button.dataset.viewerData).
    """
    return json.dumps(doc.viewer_data(position), ensure_ascii=False)


@register.filter
def chunkviewer_json(chunk_meta):
    """Données du lecteur en JSON, pour les chunks d'un document."""
    logger.info(f"chunk_meta= {chunk_meta}")
    logger.info(f"chunk_meta= {chunk_meta.get("doc_type")}")
    doctype = doctypes.get(chunk_meta.get("doc_type"))  
    return json.dumps(doctype.chunkviewer_data(chunk_meta), ensure_ascii=False)


@register.filter
def get_icon(chunk_meta):
    """Retourne l'icône d'un chunk"""
    doctype = doctypes.get(chunk_meta.get("doc_type"))  
    return doctype.icon
        
@register.filter
def get_position(chunk_meta):
    """Retourne la position d'un chunk à afficher"""
    doctype = doctypes.get(chunk_meta.get("doc_type"))  
    return doctype.get_position(chunk_meta)
        

    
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


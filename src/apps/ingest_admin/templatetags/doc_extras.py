"""
ingest_admin/templatetags/doc_extras.py

Balises de gabarit pour afficher un CorpusDocument sans jamais tester son type.

    {% load doc_extras %}
    {% viewer doc %}                      lecteur du document (début)
    {% viewer doc chunk.metadata %}       lecteur ouvert à la position d'un chunk
    <a href="{{ doc|open_url:chunk.metadata }}">Source</a>
    <img src="{{ doc.thumbnail_url }}">   vignette ("" si le type n'en a pas)
"""
import json
from django import template
from django.template.loader import select_template

register = template.Library()


@register.simple_tag
def viewer(doc, position=None):
    """
    Rend le template du lecteur propre au type : ingest_admin/viewers/<viewer>.html.
    Un type sans template dédié utilise viewers/default.html.
    Le template reçoit `doc` et `data` (= doc.viewer_data(position)).
    """
    data = doc.viewer_data(position)
    template_ = select_template([
        f"ingest_admin/viewers/{data['viewer']}.html",
        "ingest_admin/viewers/default.html",
    ])
    return template_.render({"doc": doc, "data": data})


@register.filter
def open_url(doc, position=None):
    """Lien qui ouvre le document à la position d'un chunk (secondes ou page)."""
    return doc.open_url(position)


@register.filter
def viewer_json(doc, position=None):
    """
    Données du lecteur au format JSON, à placer dans un attribut data-* :
    L'échappement automatique protège les guillemets de l'attribut ; en JavaScript,
    `JSON.parse(button.dataset.viewerData)` redonne le dictionnaire.
    """
    return json.dumps(doc.viewer_data(position), ensure_ascii=False)

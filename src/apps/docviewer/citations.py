"""
docviewer/citations.py

Transforme les chunks renvoyés par le retrieval (chat, page de test) en citations
affichables : un CorpusDocument + la position du passage. Une seule requête SQL.
Le gabarit n'a plus qu'à écrire `{{ c.document|viewer_json:c.position }}`.
"""
from dataclasses import dataclass, field
from uuid import UUID

from docviewer.access import allowed_levels
from ingest import doctypes
from ingest.models import CorpusDocument


@dataclass
class Citation:
    document: CorpusDocument
    position: dict = field(default_factory=dict)   # {"start","end"} | {"page"} | {"char_start","char_end"}
    text: str = ""                                 # texte du chunk
    chunk_id: str = ""


def _as_uuid(value) -> UUID | None:
    try:
        return UUID(str(value))
    except (ValueError, TypeError):
        return None


def resolve_citations(retrieved, user) -> list[Citation]:
    """
    `retrieved` : chunks du retrieval, chacun avec `.metadata` (dict) et `.page_content`
    (documents LangChain). Les métadonnées contiennent `document_id` et la position.

    L'ordre est conservé. Sont écartés : les chunks sans `document_id` valide, dont le
    document n'existe plus, ou dont le niveau d'accès est interdit à `user` (défense
    en profondeur : le retrieval doit déjà filtrer sur `access_level`).
    """
    entries = []
    for item in retrieved:
        metadata = getattr(item, "metadata", None) or {}
        doc_id = _as_uuid(metadata.get("document_id"))
        if doc_id:
            entries.append((doc_id, metadata, getattr(item, "page_content", "")))

    documents = (
        CorpusDocument.objects
        .filter(pk__in={e[0] for e in entries}, access_level__in=allowed_levels(user))
        .select_related("source")
        .in_bulk()
    )
    citations = []
    for doc_id, metadata, text in entries:
        document = documents.get(doc_id)
        if document is None:
            continue
        position = {k: metadata[k] for k in doctypes.POSITION_KEYS if metadata.get(k) is not None}
        citations.append(Citation(document, position, text, str(metadata.get("chunk_id", ""))))
    return citations

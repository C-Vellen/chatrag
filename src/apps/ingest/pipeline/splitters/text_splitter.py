from typing import Any
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from ingest.models import Collection, CorpusDocument
from ingest.doctypes import TEXT, MARKDOWN



def text_splitter(doc:CorpusDocument) -> list[Document]:
    """Découpe le script d'un document text ou markdown en chunks
    Args:
        doc (CorpusDocument): objet CorpusDocument de type text ou markdown avec un champ script
    Returns:
        list[Document]: liste de chunks, avec metadata repérant la position du chunk dans le texte d'origine (index)
    """
    
    if doc.doc_type not in [TEXT.key, MARKDOWN.key] or doc.script_status != doc.ScriptStatus.READY:
        return False
    collection = doc.collection
    
    segments = doc.script
    sep = "\n\n"
    full_text = sep.join(seg["text"] for seg in segments if seg.get("text"))
    if not full_text:
        return []
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=collection.chunk_size,
        chunk_overlap=collection.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        strip_whitespace=False,
        # add_start_index=True,   # Ajoute la position d'origine dans les métadonnées
    )
    raw_chunks = splitter.split_text(full_text)
        
    chunks: list[Document] = []
    search_from = 0

    for chunk_txt in raw_chunks:
        c_start = full_text.find(chunk_txt, search_from)
        if c_start == -1:
            c_start = full_text.find(chunk_txt)
        c_end = c_start + len(chunk_txt)
        search_from = max(c_start + 1, c_end - collection.chunk_overlap)

        chunks.append(
            Document(
                page_content=chunk_txt,
                metadata={
                    "video_id": None,
                    "duration": None,
                    "start_time": None,
                    "end_time": None,
                    "start_index": c_start,
                    "end_index": c_end,
                    "page": None,
                    "page_ratio_start": None,
                    "page_ratio_end": None,
                },
            )
        )
        
    return chunks
        
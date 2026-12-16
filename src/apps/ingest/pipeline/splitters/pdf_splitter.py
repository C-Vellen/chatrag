from typing import Any
import logging
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from ingest.models import Collection, CorpusDocument
from ingest.doctypes import PDF

logger = logging.getLogger(__name__)


def pdf_splitter(doc:CorpusDocument) -> list[Document]:
    """Découpe le script d'un document pdf en chunks
    Args:
        doc (CorpusDocument): objet CorpusDocument de type pdf avec un champ script
    Returns:
        list[Document]: liste de chunks, avec metadata repérant la position du chunk 
        dans le texte d'origine (page et position approximative dans la page en %)
    """
    
    if doc.doc_type != PDF.key or doc.script_status != doc.ScriptStatus.READY:
        return False
    collection = doc.collection
    segments = doc.script
        
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=collection.chunk_size,
        chunk_overlap=collection.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        strip_whitespace=False,
    )
    chunks: list[Document] = []
    page_count = len(segments)

    for seg in segments:
        page_num = seg.get("page")
        page_text = seg.get("text", "")
        if not page_text:
            continue
        page_len = len(page_text)
        search_from = 0

        raw_chunks = splitter.split_text(page_text)

        for chunk_txt in splitter.split_text(page_text):
            p_start = page_text.find(chunk_txt, search_from)
            if p_start == -1:
                p_start = page_text.find(chunk_txt)
            p_end = p_start + len(chunk_txt)
            search_from = max(p_start + 1, p_end - collection.chunk_overlap)
            logger.info(f"Numérotation: {page_num}/{page_count}")
            chunks.append(
                Document(
                    page_content=chunk_txt,
                    metadata={
                        "video_id": None,
                        "duration": None,
                        "start_time": None,
                        "end_time": None,
                        "start_index": p_start,
                        "end_index": p_end,
                        "page": page_num,
                        "page_ratio_start": round(p_start / page_len, 2),
                        "page_ratio_end": round(p_end / page_len, 2),
                        "page_count": page_count
                    },
                )
            )
            
    return chunks
    
    
    
    return None
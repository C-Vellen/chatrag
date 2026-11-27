from typing import Any
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from ingest.models import Collection, CorpusDocument
from ingest.doctypes import YOUTUBE 


def youtube_splitter(doc:CorpusDocument) -> list[Document]:
    """Découpe le script d'une video youtube en chunks
    Args:
        doc (CorpusDocument): objet CorpusDocument de type youtube avec un champ script
    Returns:
        list[Document]: liste de chunks, avec metadata repérant la position du chunk dans le texte d'origine (timestamp)
    """
    
    if doc.doc_type != YOUTUBE.key or doc.script_status != doc.ScriptStatus.READY:
        return False
    collection = doc.collection
    segments = doc.script
    
    full_text_parts: list[str] = []
    seg_spans: list[tuple[int, int, float, float]] = []  # (char_start, char_end, t_start, t_end)
    sep = " "

    cursor = 0
    for idx, seg in enumerate(segments):
        txt = seg["text"]
        if not txt:
            continue
        if idx > 0 and full_text_parts:
            full_text_parts.append(sep)
            cursor += len(sep)

        start_c = cursor
        end_c = start_c + len(txt)
        full_text_parts.append(txt)
        seg_spans.append((start_c, end_c, float(seg["start"]), float(seg["end"])))
        cursor = end_c

    full_text = "".join(full_text_parts)
    if not full_text or not seg_spans:
        return []  
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=collection.chunk_size,
        chunk_overlap=collection.chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", ". ", " ", ""], # Séparateurs par ordre de priorité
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

        # Segments qui chevauchent [c_start, c_end]
        overlapping = [
            (s_c, e_c, t_s, t_e)
            for (s_c, e_c, t_s, t_e) in seg_spans
            if e_c > c_start and s_c < c_end
        ]

        if overlapping:
            first_sc, first_ec, first_ts, first_te = overlapping[0]
            last_sc, last_ec, last_ts, last_te = overlapping[-1]

            # Interpolation linéaire dans le premier et le dernier segment
            r_start = (c_start - first_sc) / max(1, first_ec - first_sc)
            r_start = min(max(r_start, 0.0), 1.0)
            start_time = round(first_ts + r_start * (first_te - first_ts), 2)

            r_end = (c_end - last_sc) / max(1, last_ec - last_sc)
            r_end = min(max(r_end, 0.0), 1.0)
            end_time = round(last_ts + r_end * (last_te - last_ts), 2)
        else:
            start_time, end_time = None, None

        chunks.append(
            Document(
                page_content=chunk_txt,
                metadata={
                    "video_id": doc.metadata.get("video_id", ""),
                    "duration": doc.metadata.get("duration", ""),
                    "start_time": start_time,
                    "end_time": end_time,
                    "start_index": c_start,
                    "end_index": c_end,
                    "page": None,
                    "page_ratio_start": None,
                    "page_ratio_end": None,
                },
            )
        )

    return chunks
    
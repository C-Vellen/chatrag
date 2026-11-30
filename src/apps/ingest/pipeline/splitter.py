from typing import Any
from datetime import datetime, date
from uuid import UUID
from django.db.models.fields.files import FieldFile
from langchain_core.documents import Document
from ingest.models import Collection, CorpusDocument
from ingest import doctypes
from ingest.pipeline.splitters.youtube_splitter import youtube_splitter
from ingest.pipeline.splitters.text_splitter import text_splitter
from ingest.pipeline.splitters.pdf_splitter import pdf_splitter


def to_str(value: UUID | FieldFile | str | None) -> str:
    """Conversion type UUID ou FieldFile en chaine de caractères"""
    if value is None:
        return ""
    if isinstance(value, FieldFile):
        return value.name or ""
    return str(value)
    
def file_url_or_empty(value: FieldFile | str | None) -> str:
    if not value:
        return ""
    if isinstance(value, FieldFile):
        try:
            return value.url
        except ValueError:
            return ""
    return str(value)
    
def format_date(value: datetime | date | str | None) -> str | None:
    """Conversion d'une date (objet datetime) en chaine ISO pour enregistrement dans les metadata"""
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def split_documents(doc: CorpusDocument) -> list[Document]:
    """
    Découpe les documents en chunks avec RecursiveCharacterTextSplitter.
    
    Args: 
        liste de Document
    
    Returns: 
        liste de chunks avec les metadata (pour chaque chunk):
        Général (commun tout chunk, tout type de doc):
        - document_id :                 identifiant du documentref
        - source        -> title :      titre du document
        - source_type   -> doc_type:    type du document (TXT, PDF, MD, YT)
        - source_origin:-> source_file: origine du document : download ou https:// ou src/documents/...
        - source_url:                   accès au lien https:// de la source (media ou externe)
        - creattiondate -> created_at
    
        Spécifique à chaque chunk , commun tout type de doc
        - index:                        index (numéro d'ordre) du chunk
        - total_index:                  nombre total de chunks du document
        - start_index:                  index du 1er caractère du chunk
        - end_index:                    index du dernier caractère du chunk

        Spécifique aux PDF:
        - total_page:     nombre total de pages
        - page:           index de la page du chunk
        - page_label:     numero de la page du chunk (=index+1)
        - creator:        info sur la création du PDF
        - producer:       info sur la création du PDF

        Spécifique aux videos youtube:
        - video_id
        - duration
        - start_time:     horodatage début du chunk (en s)
        - end_time:       horodatage fin du chunk (en s)
    """
    
    doc_type = doc.doc_type
    print("\ningest/pipeline/splitter.split_documents")
    
    # Mettre les fonctions *_splitter dans doctypes.py
    if doc.doc_type == doctypes.YOUTUBE.key:
        chunks = youtube_splitter(doc)
    elif doc.doc_type in [doctypes.TEXT.key, doctypes.MARKDOWN.key]:
        chunks = text_splitter(doc)
    elif doc.doc_type == doctypes.PDF.key:
        chunks = pdf_splitter(doc)    
    else:
        chunks = []
        
    for index, chunk in enumerate(chunks):
        chunk.metadata.update(
            {
                "index":        index,
                "total_index":  len(chunks),
                "document_id":  to_str(doc.id),
                "title":        to_str(doc.title),
                "source":       to_str(doc.source),
                "category":     to_str(doc.category),
                "doc_type":     to_str(doc.doc_type),
                "source_url":   to_str(doc.source_url),
                "source_file":  to_str(doc.source_file),
                "created_at":   format_date(doc.created_at),
            }
        )
        
    return chunks
        
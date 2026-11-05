from pathlib import Path
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from ingest.models import CorpusDocument

    
def load_documents(documentref: CorpusDocument) -> list[Document]:
    """
    Créé un objet Document depuis un objet CorpusDocument
    
    Args:
        documentref avec les champs:
        - id :              identifiant du documentref
        - source :          titre du document
        - doc_type:         type du document (txt, pdf, md, yt)
        - source_origin:    origine du document : download ou https:// ou src/documents/...
        - source_url:       accès au lien https:// de la source (media ou externe)
        - source_file:      fichier .pdf ou .txt (contenu du document)
        - creattiondate
        [champs facultatifs]
        - video_id:         identifiant youtube
        - "timestamp":      dictionnaire horodatage {index: starttime} si le "content" provient d'une video
         
    Returns: 
        objet "Document" contenant le texte de source_file du document et les metadonnées:
        - doc.metadata[ "document-id"]:     identifiant du documentref
        - doc.metadata["source"]:           titre du document
        - doc.metadata["source_type"]:      type du document (TXT, PDF, MD, YT)
        - doc.metadata["source_origin"]:    origine du document : download ou https:// ou src/documents/...
        - doc.metadata["video_id"]:         null ou identifiant youtube
    """
    filepath = Path(documentref.source_file.path)
    if documentref.doc_type == "pdf":
        docs = PyPDFLoader(filepath).load()
    else:
        docs = TextLoader(filepath).load()
        
    for doc in docs:    
        doc.metadata["document_id"] = str(documentref.id)
        doc.metadata["source"] = documentref.title
        doc.metadata["source_type"] = documentref.doc_type
        doc.metadata["source_origin"] = documentref.source_origin
        doc.metadata["source_url"] = documentref.source_url
        doc.metadata["video_id"] = documentref.video_id
        doc.metadata["duration"] = documentref.duration
        
    return docs        
    
    
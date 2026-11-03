import uuid
from django.core.files.uploadedfile import UploadedFile
from django.core.exceptions import ObjectDoesNotExist
from ingest.models import CorpusDocument

from sources import services as sources_services
from sources.exceptions import SourceError


def add_manual_document(uri:str, file:UploadedFile) ->None:
    """
    Ajoute à la liste des documents un ou des docuemnts téléchargeable en local ou en distant
    
    Args:
        uri (str): URI d'un fichier ou d'un dossier de fichiers: 
            ex:     "file://path/to/directory/"
                    "file://path/to/file"
                    "https://example.com/path/to/file"
                    
        file (UploadedFile): fichier téléchargé
    """
    try:
        source = sources_services.get_manual_source()
    except ObjectDoesNotExist:
        raise SourceError("Aucune source d'imports manuels active n'est configurée.")

    # boucler de façon récursive sur l'uri si c'est un nom de dossier    
    print(f"---add_manual_documents--- : uri={uri} | file={file}")
    
    return sources_services.add_manual_document(
        source,
        uploaded_file=file,   # file  ->  uploaded_file
        url=uri,              # uri   ->  url
    )
    
    


def sync_from_source(source_id:str) ->None:
    """
    Synchronise la liste des documents de CorpusDocument
    avec la liste des docuemnt de la base documentaire source
    
    Args: 
        source: identifiant de la source de la base documentaire
    """
    print(f"---sync_from_source--- source_id={source_id}")


def script_documents(doc_ids:list[uuid.UUID]) ->None:
    """
    Vérifie si le script des documents existe et sinon lance le scriptage 

    Args:
        doc_ids: liste des ids des documents à scripter
    """
    print("--- script_documents --- :", doc_ids)


def ingest_documents(doc_ids:list[uuid.UUID]) ->None:
    """
    Vérifie si le script des documents existe et sinon lance le scriptage + ingestion
    Vérifie si l'embedding des documents existe et sinon lance l'ingestion

    Args:
        doc_ids (list[uuid.UUID]): liste des ids des documents à ingérer
    """
    print("--- ingest_documents --- :", doc_ids)


def purge_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Supprime les embeddings des documents sélectionnés
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """    
    
    print("--- purge_documents --- :", doc_ids)
    
    
def delete_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Supprime les embeddings des documents sélectionnés
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """
    print("--- purge_documents --- :", doc_ids)
    
    
        
    
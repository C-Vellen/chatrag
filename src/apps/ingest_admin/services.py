import uuid
from django.core.files.uploadedfile import UploadedFile
from django.core.exceptions import ObjectDoesNotExist

from ingest.models import CorpusDocument
from ingest.inspector import delete_chunks, delete_document
from ingest.exceptions import UnknownDocumentError, ProtectedDocumentError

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
        Purge les embeddings des documents sélectionnés, mais garde les documents
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """    
    success_delete_list = []
    unknown_delete_list = []
    
    doc_ids[1] = 123
    for doc_id in doc_ids:
        nb = delete_chunks(doc_id)
        del_chunks_msg = f" -> {nb} chunks nettoyés" if nb != 0 else "aucun chunk trouvé."
        try:
            doc = CorpusDocument.objects.get(id=doc_id)
            doc.status = doc.Status.NEW
            title = doc.title
            doc.save()
            success_delete_list.append((title, nb,)) 
            # success_delete_list.append(f"Document \"{title[:20]}...\" : {del_chunks_msg}.")
        except CorpusDocument.DoesNotExist:
            # Le document est introuvable -> on nettoie les chunks:
            unknown_delete_list.append((doc_id ,nb,))
            # unknown_delete_list.append(str(e) + del_chunks_msg)
            
    return {
        "success": success_delete_list,
        "unknown": unknown_delete_list, 
    }
    
    
def delete_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Supprime les embeddings et les documents sélectionnés
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """   
    
    success_delete_list = []
    unknown_delete_list = []
    protected_delete_list = []
    
    doc_ids[1] = 123
    
    for doc_id in doc_ids:
        try:
            title = delete_document(doc_id)
            nb = delete_chunks(doc_id)
            success_delete_list.append((title, nb,)) 
            # success_delete_list.append(f"Document \"{title[:20]}...\" supprimés avec succès + {nb} chunks supprimés.")
        except UnknownDocumentError as e:
            # Le document est introuvable -> on nettoie les chunks:
            nb = delete_chunks(doc_id)
            print("=======> e= ", e)
            unknown_delete_list.append((str(e) ,nb,))
            
            # del_chunks_msg = f" -> {nb} chunks nettoyés" if nb != 0 else " -> aucun chunk trouvé."
            # unknown_delete_list.append(str(e) + del_chunks_msg)
        except ProtectedDocumentError as e:
            protected_delete_list.append(str(e))
            
    return {
        "success": success_delete_list,
        "unknown": unknown_delete_list, 
        "protected": protected_delete_list 
    }
    
   
    
    
    

        
   
    
    
       
    
    
        
    
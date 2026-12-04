import logging
import uuid
import time
from dataclasses import asdict
from collections import Counter
from django.core.files.uploadedfile import UploadedFile
from django.core.exceptions import ObjectDoesNotExist

from ingest import services as ingest_services
from ingest.models import Source, CorpusDocument
from sources.schemas import SyncReport
from ingest.inspector import delete_chunks, delete_document
from ingest.exceptions import UnknownDocumentError, ProtectedDocumentError
from ingest_admin.tasks import sync_source_task, script_document_task, ingest_document_task
from ingest.schemas import IngestBatch

from sources import services as sources_services
from sources.exceptions import SourceError

from sources.registry import get_extractor_class


logger = logging.getLogger(__name__)

MAX_PROGRESS_IDS = 200

def add_manual_document(uri:str, file:UploadedFile, update:bool=False, with_script:bool=False) ->None:
    """
    Ajoute à la liste des documents un ou des docuemnts téléchargeable en local ou en distant
    Args:
        uri (str): URI d'un fichier ou d'un dossier de fichiers: 
            ex:     "file://path/to/directory/"
                    "file://path/to/file"
                    "https://example.com/path/to/file"
                    
        file (UploadedFile): fichier téléchargé
        with_script (bool):
            False: pas de script demandé (plus rapide), 
            True: l'utilisateur demande à scripter dans la foulée:
                si "script_from_source"=True : la source fournit le script dans doc_remote
                si "script_from_source"=False : le script sera extrait de extractor
        
    Ne lance aucune ingestion.
    
    """
    try:
        source = sources_services.get_manual_source()
    except ObjectDoesNotExist:
        raise SourceError("Aucune source d'imports manuels active n'est configurée.")

    # boucler de façon récursive sur l'uri si c'est un nom de dossier    
    logger.info(f"uri={uri} | file={file}")
    logger.info(f"with_script={with_script} | update={update}")
    
    return sources_services.add_manual_document(
        source, 
        uploaded_file=file,   # file  ->  uploaded_file
        url=uri,              # uri   ->  url
        update=update,
        with_script=with_script
    )
    

def sync_from_source(source_id:str, update: bool=False, with_script=False) ->SyncReport | IngestBatch:
    """
    Synchronise les documents de la source avec les documents de CorpusDocument
    Args:   
        source (str): identifiant de la source de la base documentaire
        update (bool):
            False: synchro rapide: 
            - nouveaux documents chargés
            - documents existants modifiés : signalés sans modfication 
            - documents disparus : signalement (sans modificaiton)
            True: synchro complète de tous les documents: 
            - nouveaux documents chargés
            - documents existants modifiés : mise à jour 
            - documents disparus : signalement (sans modification)
        with_script (bool):
            False: pas de script demandé (plus rapide), 
            True: l'utilisateur demande à scripter dans la foulée:
                si "script_from_source"=True : la source fournit le script dans doc_remote
                si "script_from_source"=False : le script sera extrait de extractor
    Ne lance aucune ingestion.
    return: - report : rapport de synchronisation de la source 
            - batch : batch des scripts lancé (si script demandé et absent après synchronisation)
    """   
    logger.info(f"source_id={source_id}")
    report = sync_source_task(source_id, update=update, with_script=with_script)
    logger.info(report.display())
    to_script_ids = report.created
    batch = IngestBatch()
    if update:
        to_script_ids += report.updated + report.unchanged
    if with_script:
        batch = add_script(to_script_ids)
        
    payload = {
        "report": report,
        "batch": batch,
    }

    return payload
        
    
def add_script(doc_ids) -> IngestBatch:
    """ 
    Scripte une sélection de documents (liste d'identifiants), sans attendre :
      - script déjà prêt (READY) ou corrigé à la main : rien à faire ;
      - déjà en cours (WIP) : ignoré ;
      - script absent (NONE) ou en erreur (ERR) : réservé (WIP) puis confié à Celery.
            si "script_from_source"=True : la source fournit le script dans doc_remote
            si "script_from_source"=False : le script sera extrait de extractor
    Renvoie le bilan ; `batch.script_queued` donne les identifiants à suivre avec `task_progress`.
    """
    batch = sources_services.claim_scripts(doc_ids)
    logger.info(f"Initialisation {batch.display()}")
    for doc_id in list(batch.script_queued):
        
        
        
        doc = CorpusDocument.objects.get(id=doc_id)
        logger.info("#################################################")
        
        logger.info(f"Doc_type: {doc.doc_type} / {doc.kind.key}")
        logger.info(get_extractor_class(doc.kind.key))
        
        try:
            result = script_document_task.delay(str(doc_id))
            batch.task_ids[doc_id] = result.id
            logger.info(batch.display())
        except Exception as exc:               # courtier (Redis...) indisponible
            logger.exception(f"Scriptage non mis en file/ document={doc_id}")
            batch.script_queued.remove(doc_id)
            batch.enqueue_errors[doc_id] = str(exc)
            CorpusDocument.objects.filter(pk=doc_id).update(
                script_status=CorpusDocument.ScriptStatus.ERROR,
                last_error=f"Script : file d'attente indisponible ({exc})"[:2000],
            )
    return batch

def ingest_documents(doc_ids) -> IngestBatch:
    """ 
    Ingère une sélection de documents (liste d'identifiants), sans attendre :
      - chunks déjà prêt (READY) ou corrigé à la main : rien à faire ;
      - déjà en cours (WIP) : ignoré ;
      - script absent (NONE) ou en erreur (ERR) : lance d'abord le script
            si "script_from_source"=True : la source fournit le script dans doc_remote
            si "script_from_source"=False : le script sera extrait de extractor
    Renvoie le bilan ; `batch.ingest_queued` donne les identifiants à suivre avec `progress`.
    """
    batch = ingest_services.claim_ingestions(doc_ids)
    logger.info(f"Initialisation {batch.display()}")
    
    for doc_id in set(list(batch.script_queued) + list(batch.ingest_queued)):
        try:
            to_script_before = doc_id in list(batch.script_queued)
            logger.info(f"to_script_before:{to_script_before}")
            result = ingest_document_task.delay(str(doc_id), to_script_before)
            
            print("result = : ingest_document_task.delay(str(doc_id), to_script_before)", result)
            
            batch.task_ids[doc_id] = result.id
            logger.info(f"Ingestion mis en file: document {str(doc_id)[:8]}, tâche {str(result.id)[:8]}")
        except Exception as exc:               # courtier (Redis...) indisponible
            logger.exception(f"Ingestion non mis en file/ document={doc_id}")
            batch.ingest_queued.remove(doc_id)
            batch.enqueue_errors[doc_id] = str(exc)
            CorpusDocument.objects.filter(pk=doc_id).update(
                script_status=CorpusDocument.ChunksStatus.ERROR,
                last_error=f"Ingestion : file d'attente indisponible ({exc})"[:2000],
            )
    return batch


def task_progress(doc_ids) -> dict:
    """
    Avancement du scriptage et de l'ingestion des documents, lu en base (survit à un rechargement de page ou à un
    redémarrage). `finished` devient vrai quand plus aucun document n'est en cours.
    """
    ids = []
    for raw in list(doc_ids)[:MAX_PROGRESS_IDS]:
        try:
            ids.append(raw if isinstance(raw, uuid.UUID) else uuid.UUID(str(raw)))
        except ValueError:
            continue

    rows = list(
        CorpusDocument.objects.filter(pk__in=ids).values_list("pk", "script_status", "chunks_status", "nb_chunks", "last_error", "title")
    )
    sc_counts = Counter(status for _, status, _, _, _, _ in rows)
    ch_counts = Counter(status for _, _, status, _, _, _ in rows)
    ScStatus = CorpusDocument.ScriptStatus
    ChStatus = CorpusDocument.ChunksStatus
    return {
        "total": len(rows),
        "sc_ready":     sc_counts[ScStatus.READY],
        "ch_ready":     ch_counts[ChStatus.READY],
        "sc_running":   sc_counts[ScStatus.IN_PROGRESS],
        "ch_running":   ch_counts[ChStatus.IN_PROGRESS],
        "error":        sc_counts[ScStatus.ERROR] + ch_counts[ChStatus.ERROR],
        "none":         sc_counts[ScStatus.NONE] + ch_counts[ChStatus.NONE],
        "finished":     sc_counts[ScStatus.IN_PROGRESS] + ch_counts[ChStatus.IN_PROGRESS] == 0,
        "sc_statuses":  {str(pk): status for pk, status, _, _, _, _ in rows},       # pour mettre les lignes à jour
        "ch_statuses":  {str(pk): status for pk,_ , status, _, _, _ in rows},       # pour mettre les lignes à jour
        "nb_chunks":    {str(pk): nb_chunks for pk,_ , _, nb_chunks, _, _ in rows},   # pour mettre les lignes à jour
        "errors":       {str(pk): message for pk, sc_status, ch_status, _, message, _ in rows if (sc_status == ScStatus.ERROR or ch_status == ChStatus.ERROR)},
        "errors_titles":{str(pk): title for pk, sc_status, ch_status, _, _, title in rows if (sc_status == ScStatus.ERROR or ch_status == ChStatus.ERROR)},
    }

    
def purge_documents(doc_ids:list[uuid.UUID]) ->None:
    """
        Purge les embeddings des documents sélectionnés, mais garde les documents
        de la BD ragdb
    
        Args:
            doc_ids (list[uuid.UUID]): liste des ids des documents à purger
    """    
    success_delete_list = []
    unknown_delete_list = []
    
    for doc_id in doc_ids:
        nb = delete_chunks(doc_id)
        del_chunks_msg = f" -> {nb} chunks nettoyés" if nb != 0 else "aucun chunk trouvé."
        try:
            doc = CorpusDocument.objects.get(id=doc_id)
            doc.nb_chunks = None
            doc.chunks_status = doc.ChunksStatus.NONE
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
    
   
    
    
    

        
   
    
    
       
    
    
        
    
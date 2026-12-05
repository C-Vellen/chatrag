import uuid
import logging
from pathlib import Path
from typing import Any
import time, random
from langchain_core.documents import Document
from django.utils import timezone
from ingest.models import Collection, CorpusDocument
from ingest import doctypes
from ingest.pipeline.splitter import split_documents
from ingest.pipeline.embedder import embed_and_store
from ingest.schemas import IngestReport, IngestBatch

logger = logging.getLogger(__name__)


def ingest_document(doc:CorpusDocument, force:bool=False, claimed:bool=False) ->dict:
    """Pipeline complète d'ingestion :  -> split → embed → store.

    Args:
        doc: document de type CorpusDocument
        
        claimed: True : l'appelant a déjà réservé le document (`claim_ingest` l'a passé à WIP,
        comme le fait la tâche Celery) ; on ne le réserve pas une seconde fois.
        force: 

    Returns:
        dict = {"ingested": bool, "nb_chunks: int}
            - True: les chunks sont bien créés et enregistrés en bd RAG, sinon False
            - nombre de chunks
    """
    if not claimed and not _claim_ingest(doc, force):
        return False
    if doc.script:
        logger.info("doc.script= True")
    else:
        logger.info("doc.script= False")
    
    # delay = random.randint(1,2)
    # delay = 10
    # time.sleep(delay)
    # print(f"... tempo de {delay}s ...")
    
    if doc.chunks_status != CorpusDocument.ChunksStatus.IN_PROGRESS or not doc.script:
        logger.info("ingestion FAIL in ingest.services.ingest_document")
        return 
    
    chunks = split_documents(doc)
    nb_chunks = len(chunks)
    logger.info(f"{doc.title}, chunk list: {nb_chunks} chunks")
    
    embed_and_store(chunks)
    doc.nb_chunks = nb_chunks
    # doc.ingested_at = 
    # doc.content_hash = 
    
    doc.chunks_status = CorpusDocument.ChunksStatus.READY
    doc.content_hash = doc.script_hash
    doc.ingested_at = timezone.now()
    doc.save(update_fields=["chunks_status", "content_hash", "ingested_at", "nb_chunks"])
    print("doc.nb_chunks", doc.nb_chunks)

    
    return {"ingested": True, "nb_chunks": nb_chunks}
    
    
def _claim_ingest(doc: CorpusDocument, force: bool) -> bool:
    """
    Passage atomique à WIP. Renvoie False si l'ingestion est déjà en cours
    (autre worker, double clic) ou déjà prêt (sauf `force`).
    Un document resté en WIP (worker interrompu) est repris par une tâche de
    nettoyage périodique, pas ici.
    """
    qs = CorpusDocument.objects.filter(pk=doc.pk).exclude(
        chunks_status=CorpusDocument.ChunksStatus.IN_PROGRESS
    )
    if not force:
        qs = qs.exclude(chunks_status=CorpusDocument.ChunksStatus.READY)
    return qs.update(chunks_status=CorpusDocument.ChunksStatus.IN_PROGRESS) == 1


def claim(doc_ids) -> IngestBatch:
    """
    Logique de comment sélectionner les documents à ingérer en fonction de leur statut de
    script, de chunk. appelé par clain_scripts ou clain_ingestions
    
    Sélection de documents à scripter (lancement direct). Réserve ceux qui en ont besoin :
      - script prêt à jour, ou corrigé à la main, chunks prêts    -> rien à faire        (skipped_ready)
      - script prêt à jour, ou corrigé à la main, chunks absents ou en erreur    -> passer à WIP, ingestion à lancer (ingest_queued)
      - script absent, obsolète ou en erreur    -> passer à WIP, scriptage + ingestion à lancer (script_ingest_queued)
      - déjà en cours                        -> ignoré              (skipped_running)
    La réservation est atomique : deux clics ou deux administrateurs ne lancent pas deux fois le
    même document. Chaque document de `queued` doit ensuite être traité par
    `ingest_document(doc, claimed=True)` (tâche Celery `ingest_admin.ingest_document`).
    """
    batch = IngestBatch()
    ordered: list[uuid.UUID] = []
    remains = []
    for raw in doc_ids:
        try:
            pk = raw if isinstance(raw, uuid.UUID) else uuid.UUID(str(raw))
        except ValueError:
            batch.invalid.append(str(raw))
            continue
        if pk not in ordered:
            ordered.append(pk)

    docs = {d.pk: d for d in CorpusDocument.objects.filter(pk__in=ordered).only("id", "chunks_status", "script_status", "script_edited")}
    for pk in ordered:
        doc = docs.get(pk)
        if doc is None:
            batch.missing.append(pk)
        elif doc.script_status == CorpusDocument.ScriptStatus.IN_PROGRESS or doc.chunks_status == CorpusDocument.ChunksStatus.IN_PROGRESS:
            batch.skipped_running.append(pk)
            
        elif doc.script_edited:
            batch.skipped_ready.append(pk)
            
        elif doc.script_status != CorpusDocument.ScriptStatus.READY or doc.script_obso:
            taken = CorpusDocument.objects.filter(
                pk=pk,
                script_status__in=[
                    CorpusDocument.ScriptStatus.NONE, 
                    CorpusDocument.ScriptStatus.READY,
                    CorpusDocument.ScriptStatus.ERROR,
                    ],
            ).update(
                script_status=CorpusDocument.ScriptStatus.IN_PROGRESS,
                last_error="",
                )      
            (batch.script_queued if taken else batch.skipped_running).append(pk)   # perdu : un autre l'a pris
        else:
            remains.append(pk)
                 
    return batch, remains
            

def claim_ingestions(doc_ids) -> IngestBatch:
    """
    Logique de comment sélectionner les documents à ingérer en focntion de leur statut de
    script, de chunk 
    
    Sélection de documents à scripter (lancement direct). Réserve ceux qui en ont besoin :
      - script prêt à jour, ou corrigé à la main, chunks prêts    -> rien à faire        (skipped_ready)
      - script prêt à jour, ou corrigé à la main, chunks absents ou en erreur    -> passer à WIP, ingestion à lancer (ingest_queued)
      - script absent, obsolète ou en erreur    -> passer à WIP, scriptage + ingestion à lancer (script_ingest_queued)
      - déjà en cours                        -> ignoré              (skipped_running)
    La réservation est atomique : deux clics ou deux administrateurs ne lancent pas deux fois le
    même document. Chaque document de `queued` doit ensuite être traité par
    `ingest_document(doc, claimed=True)` (tâche Celery `ingest_admin.ingest_document`).
    """
    
    batch, remains = claim(doc_ids)
    claimables = set(list(batch.script_queued) + list(remains))
    
    # print("batch-frem ingest.services.claim_ingestions START : ", batch, remains)
    
    
    docs = {d.pk: d for d in CorpusDocument.objects.filter(pk__in=claimables).only("id", "chunks_status", "script_status", "script_edited")}
    for pk in claimables:
        doc = docs.get(pk)
        print("1******** sc_status: ", doc.script_status,  "doc.chunks_status: ", doc.chunks_status, "ch_obso: ", doc.chunks_obso )
        
        # print("doc in remains: ", doc.script_status, doc.chunks_status, doc.chunks_obso)
    
        if doc.chunks_obso or doc.chunks_status != CorpusDocument.ChunksStatus.READY:
            taken = CorpusDocument.objects.filter(
                pk=pk,
                chunks_status__in=[
                    CorpusDocument.ChunksStatus.NONE, 
                    CorpusDocument.ChunksStatus.READY,
                    CorpusDocument.ChunksStatus.ERROR
                    ],
            ).update(
                chunks_status=CorpusDocument.ChunksStatus.IN_PROGRESS,
                last_error="",
                )     
            print("taken: ", taken) 
            if taken:
                print("taken=True")
            else:
                print("taken=False")
            print("2******** sc_status: ", doc.script_status,  "doc.chunks_status: ", doc.chunks_status, "ch_obso: ", doc.chunks_obso )
            (batch.ingest_queued if taken else batch.skipped_running).append(pk)   # perdu : un autre l'a pris 
            
        else:
            batch.skipped_ready.append(pk)
    # print("batch-frem ingest.services.claim_ingestions END : ", batch, remains)
    # batch.ingest_queued.extend(batch.script_queued)
    print("***************************************")
    print(batch)
    print("***************************************")
    
    return batch








"""
sources/schemas.py

Formats d'échange entre connecteurs, extracteurs et services.
Dataclasses pures : aucune dépendance à Django ni à la base de données.
C'est le contrat entre le code spécifique à un client et le cœur.
"""
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import UUID
from django.http import JsonResponse

logger = logging.getLogger(__name__)

@dataclass
class IngestReport:
    """Bilan d'un scriptage par lot (`script_documents`), par identifiant de CorpusDocument."""

    done: list[UUID] = field(default_factory=list)       # chunks enregistrés
    skipped: list[UUID] = field(default_factory=list)    # déjà prêt, ou déjà en cours
    failed: dict[UUID, str] = field(default_factory=dict)  # id -> message d'erreur


@dataclass
class IngestBatch:
    """Résultat de la réservation d'une sélection de documents à ingérer (`claim_scripts` et `claim_ingestions`)."""

    script_queued: list[UUID]       = field(default_factory=list)  # réservés (script+chunks_status = WIP) : script à lancer
    ingest_queued: list[UUID]       = field(default_factory=list)  # réservés (script+chunks_status = WIP) : script + ingest à lancer
    skipped_ready: list[UUID]       = field(default_factory=list)  # chunks déjà prêts : rien à faire
    skipped_running: list[UUID]     = field(default_factory=list)  # déjà en cours
    missing: list[UUID]             = field(default_factory=list)  # identifiant inconnu
    invalid: list[str]              = field(default_factory=list)  # identifiant mal formé
    enqueue_errors: dict[UUID, str] = field(default_factory=dict)  # file d'attente indisponible
    task_ids: dict[UUID, str]       = field(default_factory=dict)  # identifiant Celery de chaque tâche envoyée
    
    @property
    def attr(self):
        """liste tous les attributs et leus valeurs"""
        return asdict(self)
    
    # def to_dict(self):
    #     """transformation en dictionnaire avec uuid au format str"""
    #     return {k:[str(uuid) for uuid in v] for k, v in asdict(self).items()}
    
    
    def display(self):
        """Mise en forme du batch pour affichage clair dans les logs avec uuid tronqués"""
        truncated_uuid_batch = {k:[str(uuid)[:4] for uuid in v] for k, v in asdict(self).items()}
        formated_batch = "\n\t".join([f"{k}: {v}" for k,v in truncated_uuid_batch.items()])
        return f"Batch: \n\tsummary:{self.summary()} \n\t{formated_batch}"

    def summary(self):
        """Retourne un résumé"""
        head = f"Lancés: {len(self.script_queued)} script(s), {len(self.ingest_queued)} ingestions."
        # head = (f"Scriptage lancé pour {len(self.script_queued)} document(s)" if self.script_queued else "Aucun script à lancer")
        # head += (f"Ingestion lancée pour {len(self.ingest_queued)} document(s)" if self.ingest_queued else "Aucune ingestion lancée")
        notes = []
        if self.skipped_ready:
            notes.append(f"{len(self.skipped_ready)} déjà prêt(s) ou corrigé(s) à la main")
        if self.skipped_running:
            notes.append(f"{len(self.skipped_running)} déjà en cours")
        if self.missing or self.invalid:
            notes.append(f"{len(self.missing) + len(self.invalid)} introuvable(s)")
        if self.enqueue_errors:
            notes.append(f"{len(self.enqueue_errors)} non lancé(s) : file d'attente indisponible")
        return head + (" (" + ", ".join(notes) + ")" if notes else "") + "."
        
    def to_dict(self):
            """transformation en dictionnaire avec uuid au format str"""
            return {
            "summary": self.summary(),
            "script_queued": [str(pk) for pk in self.script_queued],
            "ingest_queued": [str(pk) for pk in self.ingest_queued],
            "task_ids": {str(pk): task_id for pk, task_id in self.task_ids.items()},
            "skipped_ready": [str(pk) for pk in self.skipped_ready],
            "skipped_running": [str(pk) for pk in self.skipped_running],
            "missing": [str(pk) for pk in self.missing],
            "invalid": self.invalid,
            "enqueue_errors": {str(pk): message for pk, message in self.enqueue_errors.items()},
        }
           
        
    def to_json(self): 
        return JsonResponse(self.to_dict())
        

"""
sources/schemas.py

Formats d'échange entre connecteurs, extracteurs et services.
Dataclasses pures : aucune dépendance à Django ni à la base de données.
C'est le contrat entre le code spécifique à un client et le cœur.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import UUID


@dataclass
class Segment:
    """Unité de script : un passage de texte, avec sa position dans la source."""

    text: str
    start: float | None = None            # secondes (vidéo)
    end: float | None = None
    page: int | None = None               # numéro de page (PDF)
    section: str = ""                     # titre de section (Markdown)


@dataclass(frozen=True)
class RemoteDocument:
    """Un document tel qu'annoncé par la base documentaire, déjà traduit."""

    external_id: str                      # identifiant stable chez le client
    title: str
    doc_type: str                         # "pdf" | "txt" | "md" | "yt"
    category: str = ""
    source_url: str = ""
    metadata: dict = field(default_factory=dict)
    access_level: str = "admin"           # "public" | "subscribers" | "admin"
    remote_updated_at: datetime | None = None
    remote_hash: str = ""                 # empreinte du contenu distant, si connue
    # Script fourni EN MÊME TEMPS que le document, si la source sait le donner (transcription
    # horodatée, texte extrait). `upsert_documents` l'enregistre et passe script_status à READY ;
    # sans script, il reste à NONE. Un texte unique avec des repères {rang du caractère: secondes}
    # se convertit avec `sources.utils.segments_from_timed_text`.
    script: list[Segment] | None = None
    # Fichier TEMPORAIRE déjà téléchargé par le connecteur (import par URL). Celui qui reçoit ce
    # RemoteDocument doit le copier dans `CorpusDocument.source_file` puis le supprimer
    # (`add_manual_document` le fait). Ignoré par `upsert_documents`.
    file_path: Path | None = None


@dataclass
class FetchedMaterial:
    """
    Matière brute renvoyée par `connector.fetch(document)`.

    Au moins un des trois champs `file_path`, `url`, `script` est renseigné.
    Si `script` est fourni (l'API du client donne déjà la transcription),
    l'extracteur générique n'est pas appelé.
    `metadata["temporary"]` vrai : le fichier est temporaire, à supprimer
    après usage.
    """

    file_path: Path | None = None
    url: str = ""
    script: list[Segment] | None = None
    mime_type: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class SyncReport:
    """Bilan d'une synchronisation ou d'un upsert."""

    # created: int = 0
    # updated: int = 0
    # unchanged: int = 0
    # removed: int = 0
    # scripted: int = 0                                         # documents dont le script est arrivé avec le catalogue
    # access_changed: list[int] = field(default_factory=list)  # ids des Document
    # errors: list[str] = field(default_factory=list)
    # success: bool = False
    
    created: list[UUID] = field(default_factory=list)
    updated: list[UUID] = field(default_factory=list)
    unchanged: list[UUID] = field(default_factory=list)
    removed: list[UUID] = field(default_factory=list)
    scripted: list[UUID] = field(default_factory=list)                                       # documents dont le script est arrivé avec le catalogue
    access_changed: list[UUID] = field(default_factory=list)  # ids des Document
    errors: list[str] = field(default_factory=list)
    success: bool = False
    
    @property
    def attr(self) -> dict:
        """liste tous les attributs et leus valeurs """
        return asdict(self)
    
    def display(self):
        """Mise en forme du rapport pour affichage avec uuid tronqués"""
        truncated_uuid_report = {k:[str(uuid)[:4] for uuid in v] for k, v in asdict(self).items() if k != "success"}
        truncated_uuid_report.update({"success": self.success})
        formated_report = "\n\t".join([f"{k}: {v}" for k,v in truncated_uuid_report.items()])
        return f"Report: \n\t{formated_report}"

    
@dataclass
class ScriptReport:
    """Bilan d'un scriptage par lot (`script_documents`), par identifiant de CorpusDocument."""

    done: list[UUID] = field(default_factory=list)       # script obtenu
    skipped: list[UUID] = field(default_factory=list)    # déjà prêt, corrigé à la main, ou déjà en cours
    failed: dict[UUID, str] = field(default_factory=dict)  # id -> message d'erreur
    
    @property
    def attr(self):
        """liste tous les attributs et leus valeurs avec uuid tronqués"""
        return dict(vars(self))
    
    def display(self):
        """Mise en forme du rapport pour affichage avec uuid tronqués"""
        truncated_uuid_report = {k:[str(uuid)[:4] for uuid in v] for k, v in dict(vars.self).items()}
        formated_report = "\n\t".join([f"{k}: {v}" for k,v in truncated_uuid_report.items()])
        return f"Report: \n\t{formated_report}"


@dataclass
class ScriptBatch:
    """Résultat de la réservation d'une sélection de documents à scripter (`claim_scripts`)."""

    queued: list[UUID] = field(default_factory=list)          # réservés (script_status = WIP) : à lancer
    skipped_ready: list[UUID] = field(default_factory=list)   # script déjà prêt ou corrigé : rien à faire
    skipped_running: list[UUID] = field(default_factory=list) # déjà en cours
    missing: list[UUID] = field(default_factory=list)         # identifiant inconnu
    invalid: list[str] = field(default_factory=list)          # identifiant mal formé
    enqueue_errors: dict[UUID, str] = field(default_factory=dict)  # file d'attente indisponible
    task_ids: dict[UUID, str] = field(default_factory=dict)        # identifiant Celery de chaque tâche envoyée

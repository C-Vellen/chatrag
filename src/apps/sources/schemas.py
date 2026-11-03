"""
sources/schemas.py

Formats d'échange entre connecteurs, extracteurs et services.
Dataclasses pures : aucune dépendance à Django ni à la base de données.
C'est le contrat entre le code spécifique à un client et le cœur.
"""
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import UUID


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


@dataclass
class Segment:
    """Unité de script : un passage de texte, avec sa position dans la source."""

    text: str
    start: float | None = None            # secondes (vidéo)
    end: float | None = None
    page: int | None = None               # numéro de page (PDF)
    section: str = ""                     # titre de section (Markdown)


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

    created: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    access_changed: list[int] = field(default_factory=list)  # ids des Document
    errors: list[str] = field(default_factory=list)
    
    
@dataclass
class ScriptReport:
    """Bilan d'un scriptage par lot (`script_documents`), par identifiant de CorpusDocument."""

    done: list[UUID] = field(default_factory=list)       # script obtenu
    skipped: list[UUID] = field(default_factory=list)    # déjà prêt, corrigé à la main, ou déjà en cours
    failed: dict[UUID, str] = field(default_factory=dict)  # id -> message d'erreur

# Proposition de Claude sur les fonctions utilitaires d'extraction :


"""
sources/utils.py

Petits utilitaires partagés par les connecteurs, les extracteurs et les services.
Fonctions pures, sans accès à la base de données.
"""
import hashlib
import re
from dataclasses import asdict
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from sources.schemas import Segment

YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be",
}
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_PATH_PREFIXES = {"embed", "shorts", "live", "v"}


# ----------------------------------------------------------------------
# YouTube
# ----------------------------------------------------------------------
def extract_youtube_id(url: str) -> str:
    """Identifiant d'une vidéo YouTube, ou "" si l'URL n'en désigne pas une."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return ""

    parts = [p for p in parsed.path.split("/") if p]
    candidate = ""
    if host.endswith("youtu.be"):
        candidate = parts[0] if parts else ""
    elif parts == ["watch"]:
        candidate = parse_qs(parsed.query).get("v", [""])[0]
    elif len(parts) >= 2 and parts[0] in YOUTUBE_PATH_PREFIXES:
        candidate = parts[1]
    return candidate if YOUTUBE_ID_RE.match(candidate) else ""


def is_youtube_url(url: str) -> bool:
    """Vrai uniquement pour une URL de vidéo (pas une chaîne ni une page d'accueil)."""
    return bool(extract_youtube_id(url))


# ----------------------------------------------------------------------
# Hash
# ----------------------------------------------------------------------
def compute_hash(data) -> str:
    """SHA-256 hexadécimal d'un contenu : bytes, str ou chemin de fichier (Path)."""
    digest = hashlib.sha256()
    if isinstance(data, Path):
        with data.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
    elif isinstance(data, str):
        digest.update(data.encode("utf-8"))
    else:
        digest.update(data)
    return digest.hexdigest()


# ----------------------------------------------------------------------
# Segments
# ----------------------------------------------------------------------
def normalize_segments(segments) -> list[Segment]:
    """
    Nettoie une liste de segments :
      - espaces superflus supprimés, segments vides écartés ;
      - tri par début si TOUS les segments sont horodatés (sinon l'ordre est conservé).
    Renvoie de nouveaux objets, les segments d'entrée ne sont pas modifiés.
    """
    cleaned = []
    for seg in segments:
        text = re.sub(r"[ \t]+", " ", seg.text or "").strip()
        if text:
            cleaned.append(Segment(text=text, start=seg.start, end=seg.end,
                                   page=seg.page, section=seg.section or ""))
    if cleaned and all(s.start is not None for s in cleaned):
        cleaned.sort(key=lambda s: s.start)
    return cleaned


def segments_to_data(segments) -> list[dict]:
    """Segments -> liste de dictionnaires, stockable dans un JSONField."""
    return [asdict(s) for s in segments]


def segments_from_data(data) -> list[Segment]:
    """Liste de dictionnaires (JSONField) -> segments. Utilisé par le chunking."""
    return [Segment(**item) for item in (data or [])]
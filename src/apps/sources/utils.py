"""
sources/utils.py

Petits utilitaires partagés par les connecteurs, les extracteurs et les services.
Fonctions pures, sans accès à la base de données.
"""
import hashlib
import re
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse
from django.core.exceptions import ValidationError

from ingest.youtube import extract_youtube_id, is_youtube_url, get_youtube_url, get_youtube_duration, get_video_info, get_video_script
from sources.schemas import Segment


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

def segments_from_raw_transcript(raw_transcript: list[dict]) -> list[Segment]:
    """
    Convertit une liste de dictionnaire raw_transcript :
        [ {"text": str, "start":float, "duration": float}, {...}, ... ] 
    en une liste de Segments
    """
    return [ Segment(
        text= raw["text"],
        start=raw["start"],
        end=raw["start"]+raw["duration"]
        ) for raw in raw_transcript ]
   

# non utilisé
def segments_from_timed_text(content: str, timestamps, duration=None) -> list[Segment]:
    """
    Convertit un texte unique et ses repères {rang du caractère: secondes} en segments horodatés.

        content    = "Bonjour le monde. Suite du texte."
        timestamps = {"0": 2, "18": 5}          (rangs en clé, texte ou entier ; secondes en valeur)
        -> [Segment("Bonjour le monde. ", start=2, end=5), Segment("Suite du texte.", start=5, end=None)]

    - Un segment va du repère à la fin du texte, ou jusqu'au repère suivant ; sa fin est le début du suivant.
    - La fin du dernier segment est `duration` (durée totale en secondes), si elle est connue.
    - Repères invalides ou hors du texte : ignorés. Texte avant le premier repère : rattaché à ce repère.
    - Sans repère : un seul segment, sans horodatage.
    """
    content = content or ""
    if not content.strip():
        return []
    marks = {}
    for rank, seconds in (timestamps or {}).items():
        try:
            position, time = int(rank), float(seconds)
        except (TypeError, ValueError):
            continue
        if 0 <= position < len(content):
            marks.setdefault(position, time)
    ordered = sorted(marks.items())
    if not ordered:
        return [Segment(text=content)]
    if ordered[0][0] > 0:
        ordered.insert(0, (0, ordered[0][1]))

    segments = []
    for index, (position, start) in enumerate(ordered):
        following = ordered[index + 1] if index + 1 < len(ordered) else None
        stop = following[0] if following else len(content)
        end = following[1] if following else (float(duration) if duration is not None else None)
        segments.append(Segment(text=content[position:stop], start=start, end=end))
    return segments


# non utilisé
def uri_validate(val):
    """ Validation d'une URI (chemin vers un fichier ou url) """
    try:
        resultat = urlparse(val)
        # Une URI valide doit au moins avoir un schéma (ex: urn, file, http) 
        # ou un chemin (path)
        if not resultat.scheme and not resultat.path:
            raise ValidationError("Ceci n'est pas une URI valide.")
    except Exception:
        raise ValidationError("Format d'URI invalide.")


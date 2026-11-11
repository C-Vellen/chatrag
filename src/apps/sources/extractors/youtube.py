import re
import requests
from pathlib import Path

from sources.exceptions import ExtractionError, RemoteUnavailable
from sources.extractors.base import BaseExtractor
from sources.registry import register_extractor
from sources.schemas import FetchedMaterial, Segment
from sources.utils import get_video_script, segments_from_raw_transcript

# Erreurs de l'API de transcription qui passent d'elles-mêmes (blocage temporaire, trop de requêtes) :
# la tâche Celery réessaie. Reconnues par le nom de la classe, pour ne pas dépendre de la bibliothèque.
TRANSIENT_YOUTUBE_ERRORS = {"RequestBlocked", "IpBlocked", "TooManyRequests", "YouTubeRequestFailed"}

@register_extractor("yt")
class YoutubeExtractor(BaseExtractor):
    """Un segment par paragraphe (blocs séparés par une ligne vide)."""

    def extract(self, material: FetchedMaterial) -> list[Segment]:
        video_id = material.metadata["video_id"]
        print("==++> ", video_id)
        if not video_id:
            raise ExtractionError("Video youtube: indentifiant introuvable.")
        try:
            raw_transcript = get_video_script(video_id) or {}
        except requests.RequestException as exc:
            raise RemoteUnavailable(f"API de transcription injoignable : {exc}") from exc
        except Exception as exc:
            if type(exc).__name__ in TRANSIENT_YOUTUBE_ERRORS:
                raise RemoteUnavailable(f"Transcription YouTube refusée pour le moment : {exc}") from exc
            raise ExtractionError(f"Transcription YouTube indisponible : {exc}") from exc
        print("==++> ", video_id, "--- DONE")
        return segments_from_raw_transcript(raw_transcript)
        
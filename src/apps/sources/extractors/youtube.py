import re
import requests
from pathlib import Path
import logging

from ingest import doctypes
from sources.exceptions import ExtractionError, RemoteUnavailable
from sources.extractors.base import BaseExtractor
from sources.registry import register_extractor
from sources.schemas import FetchedMaterial, Segment
from sources.utils import extract_youtube_id, get_video_info, get_video_script, segments_from_raw_transcript

logger = logging.getLogger(__name__)


# Erreurs de l'API de transcription qui passent d'elles-mêmes (blocage temporaire, trop de requêtes) :
# la tâche Celery réessaie. Reconnues par le nom de la classe, pour ne pas dépendre de la bibliothèque.
TRANSIENT_YOUTUBE_ERRORS = {"RequestBlocked", "IpBlocked", "TooManyRequests", "YouTubeRequestFailed"}

@register_extractor("yt")
class YoutubeExtractor(BaseExtractor):
    """Un segment par paragraphe (blocs séparés par une ligne vide)."""
    
    @property
    def doc_type(self):
        return doctypes.get("yt")
    
    def video_id_extractor(self, material: FetchedMaterial) -> FetchedMaterial:
        """récupère video_id"""
        url = material.url
        if not url:
            raise ExtractionError("Video youtube: url introuvable.")
        video_id = extract_youtube_id(url)
        if not video_id:
            raise ExtractionError("Video youtube: indentifiant introuvable.")
        material.metadata.update({"video_id": video_id})
        return material
        
    def metainfo_extractor(self, material: FetchedMaterial) -> FetchedMaterial:
        """récupère les metadonnées titre, durée, date"""
        url = material.url
        if not url:
            raise ExtractionError("Video youtube: url introuvable.")
        metadata = get_video_info(url)
        video_id_alt = metadata.pop("video_id", "")
        material.metadata.update(metadata)
        return material, video_id_alt

    def script_extractor(self, material: FetchedMaterial) -> list[Segment]:
        """ récupère le script d'une video youtube"""
        video_id = material.metadata.get("video_id")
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
        logging.info(f"script video {video_id} : -DONE")
        return segments_from_raw_transcript(raw_transcript)
        
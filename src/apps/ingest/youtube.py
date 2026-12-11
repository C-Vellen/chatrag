"""
ingest/youtube.py

Lecture des URL YouTube. Fonctions pures, sans dépendance : placées dans `ingest`
(couche la plus basse) pour que `doctypes`, `sources` et `ingest_admin` partagent
UNE seule définition de « qu'est-ce qu'une URL de vidéo ».
"""
import os
import re
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import logging
from urllib.parse import parse_qs, urlparse
from datetime import datetime
from zoneinfo import ZoneInfo
from youtube_transcript_api import YouTubeTranscriptApi
import yt_dlp
from django.utils.dateparse import parse_duration
from src.config import env


logger = logging.getLogger(__name__)


YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be",
}
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_PATH_PREFIXES = {"embed", "shorts", "live", "v"}


def extract_youtube_id(url: str) -> str:
    """
    Identifiant d'une vidéo YouTube, ou "" si l'URL n'en désigne pas une.
    L'identifiant renvoyé est validé (11 caractères sûrs) : il peut être inséré
    tel quel dans une URL ou un attribut HTML.
    """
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


def get_youtube_url(video_id: str) -> str:
    """Retourne l'url d"une video youtibe à partir de video_id"""
    return f"https://youtube.com/watch?v={video_id.strip()}"



def get_youtube_duration(video_id: str) -> int | None:
    """Retourne la durée d'une video youtube en secondes en utilisant l'API
    YouTube Data API v3. Nécessite une YOUTUBE_API_KEY à réserver sur Console Google Cloud.
    Args:
        video_id (str): identifiant video youtube
    Returns:
        int | None: durée en secondes, ou None si la durée n'est pas obtenue 
        après 3 tentatives ou 5s (video privée, inexistante, problème de connexion,...)
    """
    url = "https://www.googleapis.com/youtube/v3/videos"
    
    params = {
        "part": "contentDetails",
        "id": video_id,
        "fields": "items(contentDetails/duration)",
        "key": env.youtube_api_key
    }

    # Configuration : 3 tentatives max, uniquement sur erreurs serveur temporaires
    retry_strategy = Retry(
        total=3,
        backoff_factor=1,  # Attend 1s, puis 2s, puis 4s entre les essais
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)

    try:
        with requests.Session() as session:
            session.mount("https://", adapter)
            # timeout=5 coupe la requête si le serveur met plus de 5s à répondre
            response = session.get(url, params=params, timeout=5)
            response.raise_for_status()  # Lève une erreur si code HTTP 4xx ou 5xx

        data = response.json()
        items = data.get("items", [])
        if not items:
            return None  # Vidéo privée, supprimée ou ID inexistant

        iso_duration = items[0]["contentDetails"]["duration"]
        duration = parse_duration(iso_duration)
        
        if duration is None:
            logger.warning(f"Format de durée non reconnu par Django ({iso_duration}) pour : {video_id}")
            return None

        return int(duration.total_seconds())
        
    except requests.exceptions.Timeout:
        logger.warning(f"Timeout (5s) lors de la récupération de la vidéo YouTube : {video_id}")
    except requests.exceptions.HTTPError as e:
        logger.error(f"Erreur HTTP YouTube ({e.response.status_code}) pour {video_id} : {e}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Erreur réseau lors de l'appel YouTube pour {video_id} : {e}")
    except (KeyError, ValueError) as e:
        logger.error(f"Impossible de parser la durée YouTube pour {video_id} : {e}")

    return None





# Extraction titre, durée, script et timestamp
def get_video_info(url:str) -> dict :
    """
    Récupère le titre et la durée d'une vidéo YouTube 
    Retourne un dictionnaire {"titre": ..., "duration": ...}
    """
    ydl_opts = {
        "quiet": True,          # N'affiche rien dans la console Django
        "skip_download": True,  # Sécurité : ne télécharge pas le fichier vidéo
        "extract_flat": True,   # Extraction rapide et superficielle des métadonnées
    }
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        raw_date = info.get('upload_date')  # Format 'AAAAMMJJ'
        print("raw_date: ", raw_date)
        
        # if raw_date and len(raw_date) == 8:
        #     year = int(raw_date[:4])
        #     month = int(raw_date[4:6])
        #     day = int(raw_date[6:])
        #     django_dt = timezone.datetime(year, month, day, tzinfo=timezone.utc)
        if raw_date:
            django_dt = datetime.strptime(raw_date, "%Y%m%d").replace(tzinfo=ZoneInfo("UTC"))
        else:
            django_dt = None
            
        logger.info("django_dt: ", django_dt)
        logger.info("django-duration", info.get("duration", 0))
        video_id = info.get("id", ""),
        return {
            "video_id": video_id,
            "title": info.get("title", f"Video Youtube {video_id}"),
            "duration": info.get("duration", 0), # durée en format secondes
            "date": django_dt
        }
        # except Exception as e:
        #     # En cas d'erreur (URL invalide, vidéo privée, etc.)
        #     print(e)
        #     return {
        #         "title": "Titre inconnu (Erreur d'extraction)",
        #         "duration": 0,
        #         "date": None 
        #     }
        
def get_video_script(video_id:str) -> dict:
    """ 
    Effectue la transcription d'une video youtube avac l'API youtube_transcript_api
    Args:
        video_id (str): id d'une video youtube
   
    Raises:
        ValueError:     L'URL de la vidéo YouTube est invalide.
        RuntimeError:   Impossible de récupérer les sous-titres
    Returns:
        list: [ {"text": str, "start":float, "duration": float}, {...}, ... ] 
    """
      
    try:
        ytt_api = YouTubeTranscriptApi()
        logger.info("------ ytt_api ------")
        fetched_transcript = ytt_api.fetch(video_id, languages=["fr", "en"])
        logger.info(fetched_transcript)
        return fetched_transcript.to_raw_data()
        
    except Exception as e:
        logger.info("erreur transcript")
        raise RuntimeError(f"Impossible de récupérer les sous-titres : {str(e)}")
    



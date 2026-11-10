"""
ingest/youtube.py

Lecture des URL YouTube. Fonctions pures, sans dépendance : placées dans `ingest`
(couche la plus basse) pour que `doctypes`, `sources` et `ingest_admin` partagent
UNE seule définition de « qu'est-ce qu'une URL de vidéo ».
"""
import re
from urllib.parse import parse_qs, urlparse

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

# ---------------- fonctions (de l'ancienne version) : titre, durée, timestamp, scriot -----
from datetime import datetime
from zoneinfo import ZoneInfo
from youtube_transcript_api import YouTubeTranscriptApi
import yt_dlp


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
            
        print("django_dt: ", django_dt)
        print("django-duration", info.get("duration", 0))
        return {
            "video_id": info.get("id"),
            "title": info.get("title"),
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
        fetched_transcript = ytt_api.fetch(video_id, languages=["fr", "en"])
        return fetched_transcript.to_raw_data()
        
    except Exception as e:
        raise RuntimeError(f"Impossible de récupérer les sous-titres : {str(e)}")
    


# A supprimer
def get_video_script_and_timestamp(video_id:str) -> dict:
    """ 
    Effectue la transcription d'une video youtube avac l'API youtube_transcript_api
    Args:
        video_id (str): id d'une video youtube
   
    Raises:
        ValueError:     L'URL de la vidéo YouTube est invalide.
        RuntimeError:   Impossible de récupérer les sous-titres
    Returns:
        dict: { "content" (str):    transcrption de la video
                "timestamp (dict):  dictionnaire horodatage {index_caractère : start_time} 
    """
    
    # Récupération des sous-titres
    
    try:
        ytt_api = YouTubeTranscriptApi()
        fetched_transcript = ytt_api.fetch(video_id, languages=["fr", "en"])
        raw_transcript = fetched_transcript.to_raw_data()
        
        print(raw_transcript)
    except Exception as e:
        raise RuntimeError(f"Impossible de récupérer les sous-titres : {str(e)}")

    # Construction du contenu et de la table de correspondance horodatage
    full_content = []
    timestamp = {}
    current_char_index = 0 # initialisation de l'index au 1er caractère

    for item in raw_transcript:
        text_segment = item["text"]
        # On arrondit le temps en secondes (ex: 3.45 -> 3) selon votre besoin
        start_time = int(round(item["start"])) # arrondi à la seconde

        # On enregistre l'index de départ de ce bloc de texte
        timestamp[current_char_index] = start_time

        # On ajoute le texte
        full_content.append(text_segment)

        # Mise à jour de l'index en comptant le texte + 1 pour l'espace de séparation
        current_char_index += len(text_segment) + 1

    # On fusionne tous les morceaux avec un espace
    full_content = " ".join(full_content)
    
    print("/"*50)
    print(full_content)
    print("/"*50)

    return {
        "content": full_content, 
        "timestamp": timestamp, 
        }


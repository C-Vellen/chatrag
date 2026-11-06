"""
sources/connectors/generic/manual.py

Connecteur d'import manuel : un fichier téléversé ou une URL saisie dans le
formulaire de l'interface d'administration.

Il n'y a pas de catalogue distant : `list_documents` ne renvoie rien. Le
connecteur sert à deux choses :

  1. `describe_input(...)` : valider l'entrée du formulaire et produire un
     `RemoteDocument` (identifiant stable, type, titre), que le service
     `upsert_documents` transforme en `CorpusDocument`.
  2. `fetch(document)` : fournir la matière brute au pipeline de script
     (fichier local, ou URL YouTube pour la transcription).
     
Script (le texte du document, avec ses horodatages ou ses pages) :
  - à l'ajout, `describe_input` le joint au `RemoteDocument` (champ `script`) ; `upsert_documents`
    le range et passe `script_status` à READY. Désactivable : option `script_on_add` de la source.
  - à la demande (`add_script` -> tâche Celery), `fetch` le produit pour les documents restés à
    NONE ou en ERROR : YouTube par l'API de transcription, fichiers par les extracteurs génériques.

Hypothèses sur le reste du code (voir l'arborescence de l'app `sources`) :
  - BaseConnector : __init__(source) fixe self.source / self.config.
  - RemoteDocument et FetchedMaterial sont des dataclasses de schemas.py.
  - register_connector est le décorateur du registre.
  - CorpusDocument.doc_type vaut "pdf", "txt", "md" ou "yt".
"""
import hashlib
import ipaddress
import logging
import mimetypes
import shutil
import socket
import tempfile
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from django.core.exceptions import ValidationError

from ingest import doctypes
from sources.connectors.base import BaseConnector
from sources.exceptions import DocumentNotFound, ExtractionError, RemoteUnavailable
from sources.registry import register_connector, get_extractor
from sources.schemas import FetchedMaterial, RemoteDocument, Segment
from sources.utils import extract_youtube_id, is_youtube_url, segments_from_timed_text
from sources.utils import get_video_info, get_video_script_and_timestamp


logger = logging.getLogger(__name__)

DEFAULT_MAX_MB = 50
MAX_REDIRECTS = 5
TIMEOUT = (5, 30)  # (connexion, lecture) en secondes
HEADERS = {"User-Agent": "rag-ingest/1.0"}
REDIRECT_CODES = {301, 302, 303, 307, 308}
# Erreurs de l'API de transcription qui passent d'elles-mêmes (blocage temporaire, trop de requêtes) :
# la tâche Celery réessaie. Reconnues par le nom de la classe, pour ne pas dépendre de la bibliothèque.
TRANSIENT_YOUTUBE_ERRORS = {"RequestBlocked", "IpBlocked", "TooManyRequests", "YouTubeRequestFailed"}


@register_connector("manual")
class ManualImportConnector(BaseConnector):
    """
    Import manuel d'un document (fichier ou URL).

    Options lues dans `source.config` :
      - access_level        : niveau d'accès par défaut ("admin" si absent)
      - max_file_mb         : taille maximale d'un fichier (défaut 50)
      - allow_private_hosts : autorise les URL vers des adresses internes
                              (intranet, dev). False par défaut (protection SSRF).
    """

    # Pas de catalogue distant : update_source() ne doit jamais le synchroniser
    # ni marquer ses documents comme « disparus ».
    has_catalog = False

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    @property
    def max_bytes(self) -> int:
        return int(self.config.get("max_file_mb", DEFAULT_MAX_MB)) * 1024 * 1024
        
    @property
    def script_on_add(self) -> bool:
        """
        Obtenir le script au moment de l'ajout (vidéo YouTube, fichiers). À False : l'ajout est
        immédiat et le script est obtenu plus tard par la tâche Celery (`add_script`).
        """
        return bool(self.config.get("script_on_add", True))

    @property
    def allow_private_hosts(self) -> bool:
        return bool(self.config.get("allow_private_hosts", False))

    # ------------------------------------------------------------------
    # Contrat BaseConnector
    # ------------------------------------------------------------------
    def check_access(self) -> None:
        """Rien à vérifier : pas d'API distante ni d'identifiants."""
        return None

    def list_documents(self, since=None):
        """Pas de catalogue : les documents arrivent via le formulaire."""
        return iter(())

    def fetch(self, document) -> FetchedMaterial:
        """
        Fournit la matière brute d'un document déjà créé.
        Priorité au fichier conservé (`source_file`), puis à l'URL.
        Si `metadata["temporary"]` est vrai, l'appelant supprime le fichier
        une fois l'extraction terminée.
        """
        if document.source_file:
            path, metadata = self._local_path(document)
            mime, _ = mimetypes.guess_type(path.name)
            return FetchedMaterial(file_path=path, mime_type=mime, metadata=metadata)

        url = (document.source_url or "").strip()
        if not url:
            raise DocumentNotFound("Document sans fichier ni URL.")

        if is_youtube_url(url):
            # Pas de fichier : le script vient de l'API de transcription, avec ses horodatages.
            video_id = extract_youtube_id(url)
            return FetchedMaterial(
                url=url,
                script=self._youtube_script(video_id),
                metadata={"video_id": video_id},
            )

        path, content_type, final_url = self._download(url, document.doc_type)
        return FetchedMaterial(
            file_path=path,
            url=url,
            mime_type=content_type,
            metadata={"temporary": True, "downloaded": True, "final_url": final_url},
        )

    # ------------------------------------------------------------------
    # Entrée du formulaire
    # ------------------------------------------------------------------
    def describe_input(
        self,
        *,
        uploaded_file=None,
        url: str = "",
        title: str = "",
        category: str = "",
        access_level: str | None = None,
        with_script: bool | None = None,
    ) -> RemoteDocument:
        """
        Valide l'entrée et renvoie un `RemoteDocument`.
        Lève `ValidationError` (affichable dans le formulaire).

        `with_script` (défaut : option `script_on_add` de la source) : obtient le script en même
        temps. Un échec n'empêche jamais l'ajout : le document est créé sans script (NONE) et le
        scriptage lancé plus tard (`add_script`) le réessaie.

        L'`external_id` dérive du contenu ou de l'URL : importer deux fois le
        même fichier ou la même URL ne crée pas de doublon.
        """
        url = (url or "").strip()
        if bool(uploaded_file) == bool(url):
            raise ValidationError("Fournir un fichier ou une URL (un seul des deux).")

        level = access_level or self.config.get("access_level", "admin")
        with_script = self.script_on_add if with_script is None else with_script
        if uploaded_file:
            return self._from_upload(uploaded_file, title, category, level, with_script)
        return self._from_url(url, title, category, level, with_script)

    def _from_upload(self, uploaded_file, title, category, level, with_script) -> RemoteDocument:
        name = Path(uploaded_file.name).name # nom avec l'extension
        title_name = Path(uploaded_file.name).stem # nom sans l'extension -> titre par défaut
        suffix = Path(name).suffix.lower()
        spec = doctypes.from_extension(suffix)
        if spec is None:
            raise ValidationError(
                f"Type de fichier non supporté : {suffix or 'sans extension'} "
                f"(attendu : {self._supported_extensions()})."
            )
        doc_type = spec.key
        if uploaded_file.size > self.max_bytes:
            raise ValidationError(
                f"Fichier trop volumineux (maximum {self.max_bytes // (1024 * 1024)} Mo)."
            )

        digest = self._hash_upload(uploaded_file, spec)
        script = self._script_from_upload(uploaded_file, spec) if with_script else None
        return RemoteDocument(
            external_id=f"file:{digest[:32]}",
            title=title.strip() or title_name,
            doc_type=doc_type,
            category=category,
            source_url="",
            metadata={
                "origin": "manual", 
                "original_filename": name,
                "size": uploaded_file.size},
            access_level=level,
            remote_updated_at=None,
            remote_hash=digest,
            script=script,
        )

    def _from_url(self, url, title, category, level, with_script) -> RemoteDocument:
        url, _ = urldefrag(url)
        self._check_url(url)

        if is_youtube_url(url):
            infos = get_video_info(url)
            video_id = infos.get("video_id")
            external_id = f"yt:{video_id}"
            doc_type = doctypes.YOUTUBE.key
            default_title = f"Vidéo YouTube {video_id}"
            title = infos.get("title", default_title)
            
            # option 1 (ancien code)
            # duration = infos.get("duration")
            # script = get_video_script_and_timestamp(video_id).get('content')
            # timestamp = get_video_script_and_timestamp(video_id).get('timestamp')
            
            # option 2 (Claude)
            script = self._script_from_url(url, doc_type) if with_script else None
            
        else:
            doc_type = self._detect_type_from_url(url)
            external_id = "url:" + hashlib.sha1(url.encode()).hexdigest()
            title = Path(urlparse(url).path).stem or urlparse(url).hostname
            script = self._script_from_url(url, doc_type) if with_script else None
            duration = None
            timestamp = None
        
        return RemoteDocument(
            external_id=external_id,
            title=title.strip(),
            doc_type=doc_type,
            category=category,
            source_url=url,
            metadata={
                "origin": "manual", 
                # "duration": duration,   # option 1
                # "script": script,       # option 1
                # "timestamp": timestamp, # option 1
                },
            access_level=level,
            remote_updated_at=None,
            remote_hash="",  # contenu inconnu avant le téléchargement
            script=script,  # option 2
        )
        
        
    # ------------------------------------------------------------------
    # Script : à l'ajout (describe_input) et à la demande (fetch, via la tâche Celery)
    # ------------------------------------------------------------------
    def _youtube_script(self, video_id: str) -> list[Segment]:
        """
        Script horodaté d'une vidéo, d'après `get_video_script_and_timestamp` (YouTube).
        Lève RemoteUnavailable (blocage ou erreur passagère : à réessayer) ou ExtractionError.
        """
        # Import différé : un module YouTube absent ou défaillant ne doit pas empêcher
        # l'enregistrement du connecteur (registre vide = « connecteur inconnu »).
        # from sources.extractors.youtube import get_video_script_and_timestamp
        try:
            result = get_video_script_and_timestamp(video_id) or {}
        except requests.RequestException as exc:
            raise RemoteUnavailable(f"API de transcription injoignable : {exc}") from exc
        except Exception as exc:
            if type(exc).__name__ in TRANSIENT_YOUTUBE_ERRORS:
                raise RemoteUnavailable(f"Transcription YouTube refusée pour le moment : {exc}") from exc
            raise ExtractionError(f"Transcription YouTube indisponible : {exc}") from exc

        content = result.get("content") or ""
        if not content.strip():
            raise ExtractionError("Transcription YouTube vide.")
        return segments_from_timed_text(content, result.get("timestamp") or {}, duration=result.get("duration"))

    @staticmethod
    def _extract_file(path: Path, doc_type: str) -> list[Segment]:
        """Texte d'un fichier local : l'extracteur générique du type (pdf, txt, md...)."""
        return get_extractor(doc_type)().extract(FetchedMaterial(file_path=path))

    @staticmethod
    def _quiet(produce, label):
        """À l'ajout, le script est un plus : un échec est consigné, jamais renvoyé à l'utilisateur."""
        try:
            return produce() or None
        except Exception as exc:
            logger.warning("Script non obtenu à l'ajout (%s) : %s", label, exc)
            return None

    def _script_from_upload(self, uploaded_file, spec):
        def produce():
            with tempfile.NamedTemporaryFile(delete=False, suffix=spec.suffix) as tmp:
                for chunk in uploaded_file.chunks():
                    tmp.write(chunk)
            path = Path(tmp.name)
            try:
                return self._extract_file(path, spec.key)
            finally:
                path.unlink(missing_ok=True)
                uploaded_file.seek(0)          # le fichier doit rester lisible pour l'enregistrement
        return self._quiet(produce, uploaded_file.name)

    def _script_from_url(self, url, doc_type):
        def produce():
            path, _, _ = self._download(url, doc_type)
            try:
                return self._extract_file(path, doc_type)
            finally:
                path.unlink(missing_ok=True)
        return self._quiet(produce, url)

    # ------------------------------------------------------------------
    # Fichiers
    # ------------------------------------------------------------------
    @staticmethod
    def _hash_upload(uploaded_file, doc_type: str) -> str:
        """Hash SHA-256 du fichier, avec contrôle de la signature d'un PDF."""
        digest = hashlib.sha256()
        first = True
        for chunk in uploaded_file.chunks():
            if first and doc_type == "pdf" and not chunk.startswith(b"%PDF-"):
                raise ValidationError("Ce fichier n'est pas un PDF valide.")
            first = False
            digest.update(chunk)
        uploaded_file.seek(0)  # le fichier doit rester lisible pour l'enregistrement
        return digest.hexdigest()

    @staticmethod
    def _local_path(document) -> tuple[Path, dict]:
        """Chemin local du fichier conservé (copie temporaire si stockage distant)."""
        stored = document.source_file
        try:
            path = Path(stored.path)
        except NotImplementedError:  # stockage objet (S3...) : pas de chemin local
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=Path(stored.name).suffix)
            with stored.open("rb") as src, tmp:
                shutil.copyfileobj(src, tmp)
            return Path(tmp.name), {"temporary": True}

        if not path.exists():
            raise DocumentNotFound(f"Fichier introuvable : {stored.name}")
        return path, {}

    # ------------------------------------------------------------------
    # URL : validation, détection du type, téléchargement
    # ------------------------------------------------------------------
    def _check_url(self, url: str) -> None:
        """http(s) uniquement, et refus des adresses internes (protection SSRF)."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValidationError("URL invalide (http ou https attendu).")
        if self.allow_private_hosts:
            return

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(parsed.hostname, port, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            raise ValidationError("Nom d'hôte introuvable.")
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                raise ValidationError("Adresse non autorisée.")

    def _open(self, url: str, method: str = "GET"):
        """Requête en flux, redirections suivies à la main (chaque étape est validée)."""
        for _ in range(MAX_REDIRECTS + 1):
            self._check_url(url)
            try:
                resp = requests.request(method, url, stream=True, headers=HEADERS,
                                        allow_redirects=False, timeout=TIMEOUT)
            except requests.RequestException as exc:
                raise RemoteUnavailable(str(exc)) from exc
            location = resp.headers.get("Location")
            if resp.status_code in REDIRECT_CODES and location:
                resp.close()
                url = urljoin(url, location)
                continue
            return resp, url
        raise RemoteUnavailable("Trop de redirections.")

    def _detect_type_from_url(self, url: str) -> str:
        """Type d'après l'extension, sinon d'après l'en-tête Content-Type (requête HEAD)."""
        spec = doctypes.from_extension(Path(urlparse(url).path).suffix)
        if spec:
            return spec.key
        try:
            resp, _ = self._open(url, method="HEAD")
        except RemoteUnavailable:
            resp = None
        if resp is not None:
            resp.close()
            content_type = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            spec = doctypes.from_content_type(content_type)
            if spec:
                return spec.key
        raise ValidationError(
            "Type de document non reconnu. Utiliser une URL se terminant par "
            f"{self._supported_extensions()}, ou une URL YouTube."        )
    
    
    @staticmethod
    def _supported_extensions() -> str:
        return ", ".join(ext for s in doctypes.all_types() for ext in s.extensions)


    def _download(self, url: str, doc_type: str) -> tuple[Path, str, str]:
        """Télécharge dans un fichier temporaire. Renvoie (chemin, content-type, URL finale)."""
        resp, final_url = self._open(url)
        tmp_path = None
        try:
            if resp.status_code in (404, 410):
                raise DocumentNotFound(url)
            if resp.status_code >= 400:
                raise RemoteUnavailable(f"HTTP {resp.status_code} pour {url}")

            declared = resp.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > self.max_bytes:
                raise ValidationError("Fichier distant trop volumineux.")

            # suffix = TYPE_TO_SUFFIX.get(doc_type, "")
            spec = doctypes.get(doc_type)
            suffix = spec.suffix
            written = 0
            first = True
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp_path = Path(tmp.name)
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    if first and spec.magic and not chunk.startswith(spec.magic):
                        raise ValidationError(
                            f"Le contenu téléchargé n'est pas un fichier {spec.label} valide.")
                    first = False
                    written += len(chunk)
                    if written > self.max_bytes:
                        raise ValidationError("Fichier distant trop volumineux.")
                    tmp.write(chunk)

            content_type = resp.headers.get("Content-Type", "").split(";")[0].strip()
            return tmp_path, content_type, final_url
        except Exception:
            if tmp_path and tmp_path.exists():
                tmp_path.unlink()
            raise
        finally:
            resp.close()

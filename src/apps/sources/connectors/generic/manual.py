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

Hypothèses sur le reste du code (voir l'arborescence de l'app `sources`) :
  - BaseConnector : __init__(source) fixe self.source / self.config.
  - RemoteDocument et FetchedMaterial sont des dataclasses de schemas.py.
  - register_connector est le décorateur du registre.
  - CorpusDocument.doc_type vaut "pdf", "txt", "md" ou "yt".
"""
import hashlib
import ipaddress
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
from sources.exceptions import DocumentNotFound, RemoteUnavailable
from sources.registry import register_connector
from sources.schemas import FetchedMaterial, RemoteDocument
from sources.utils import extract_youtube_id, is_youtube_url, get_video_info, get_video_script_and_timestamp

#--- A SUPPRIMER ---------
EXTENSION_TO_TYPE = {
    ".pdf": "pdf",
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
}
CONTENT_TYPE_TO_TYPE = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/x-markdown": "md",
}
TYPE_TO_SUFFIX = {"pdf": ".pdf", "txt": ".txt", "md": ".md"}
#-------------------------------


DEFAULT_MAX_MB = 50
MAX_REDIRECTS = 5
TIMEOUT = (5, 30)  # (connexion, lecture) en secondes
HEADERS = {"User-Agent": "rag-ingest/1.0"}
REDIRECT_CODES = {301, 302, 303, 307, 308}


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
            return FetchedMaterial(
                url=url,
                metadata={"video_id": extract_youtube_id(url)},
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
    ) -> RemoteDocument:
        """
        Valide l'entrée et renvoie un `RemoteDocument`.
        Lève `ValidationError` (affichable dans le formulaire).

        L'`external_id` dérive du contenu ou de l'URL : importer deux fois le
        même fichier ou la même URL ne crée pas de doublon.
        """
        url = (url or "").strip()
        if bool(uploaded_file) == bool(url):
            raise ValidationError("Fournir un fichier ou une URL (un seul des deux).")

        level = access_level or self.config.get("access_level", "admin")
        if uploaded_file:
            return self._from_upload(uploaded_file, title, category, level)
        return self._from_url(url, title, category, level)

    def _from_upload(self, uploaded_file, title, category, level) -> RemoteDocument:
        name = Path(uploaded_file.name).name # nom avec l'extension
        title_name = Path(uploaded_file.name).stem # nom sans l'extension -> titre par défaut
        suffix = Path(name).suffix.lower()
        # doc_type = EXTENSION_TO_TYPE.get(suffix)
        # if doc_type is None:
        #     raise ValidationError(
        #         f"Type de fichier non supporté : {suffix or 'sans extension'} "
        #         f"(attendu : {', '.join(sorted(EXTENSION_TO_TYPE))})."
        #     )
        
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

        digest = self._hash_upload(uploaded_file, doc_type)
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
        )

    def _from_url(self, url, title, category, level) -> RemoteDocument:
        url, _ = urldefrag(url)
        self._check_url(url)

        if is_youtube_url(url):
            infos = get_video_info(url)
            video_id = infos.get("video_id")
            default_title = f"Vidéo YouTube {video_id}"
            title = infos.get("title", default_title)
            duration = infos.get("duration")
            external_id = f"yt:{video_id}"
            doc_type = doctypes.YOUTUBE.key
            script = get_video_script_and_timestamp(video_id).get('content')
            timestamp = get_video_script_and_timestamp(video_id).get('timestamp')
            
        else:
            doc_type = self._detect_type_from_url(url)
            external_id = "url:" + hashlib.sha1(url.encode()).hexdigest()
            title = Path(urlparse(url).path).stem or urlparse(url).hostname
            script = "aaa"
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
                "duration": duration, 
                "script": script,
                "timestamp": timestamp,
                },
            access_level=level,
            remote_updated_at=None,
            remote_hash="",  # contenu inconnu avant le téléchargement
        )
 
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
        # doc_type = EXTENSION_TO_TYPE.get(Path(urlparse(url).path).suffix.lower())
        # if doc_type:
        #     return doc_type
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
            # doc_type = CONTENT_TYPE_TO_TYPE.get(content_type)
        #     if doc_type:
        #         return doc_type
        # raise ValidationError(
        #     "Type de document non reconnu. Utiliser une URL se terminant par "
        #     ".pdf, .txt ou .md, ou une URL YouTube."
            spec = doctypes.from_content_type(content_type)
            if spec:
                return spec.key
        raise ValidationError(
            "Type de document non reconnu. Utiliser une URL se terminant par "
            f"{self._supported_extensions()}, ou une URL YouTube."        )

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
                #     if first and doc_type == "pdf" and not chunk.startswith(b"%PDF-"):
                #         raise ValidationError("Le contenu téléchargé n'est pas un PDF.")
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

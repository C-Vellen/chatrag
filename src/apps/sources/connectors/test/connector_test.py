"""
sources/connectors/test/connector_test.py

Connecteur test de synchronisation d'une source
"""
import hashlib
import ipaddress
import logging
import mimetypes
import shutil
import socket
import tempfile
from time import sleep
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse
from dataclasses import replace
from pypdf import PdfReader


import requests
from django.core.exceptions import ValidationError
from celery.utils.log import get_task_logger

from ingest import doctypes
from ingest.models import CorpusDocument
from sources.connectors.base import BaseConnector
from sources.exceptions import DocumentNotFound, ExtractionError, RemoteUnavailable
from sources.registry import register_connector, get_extractor_class
from sources.schemas import FetchedMaterial, RemoteDocument, Segment
from sources.utils import extract_youtube_id, is_youtube_url
from sources.utils import get_video_info

logger = logging.getLogger(__name__)

DEFAULT_MAX_MB = 50
MAX_REDIRECTS = 5
TIMEOUT = (5, 30)  # (connexion, lecture) en secondes
HEADERS = {"User-Agent": "rag-ingest/1.0"}
REDIRECT_CODES = {301, 302, 303, 307, 308}
# Erreurs de l'API de transcription qui passent d'elles-mêmes (blocage temporaire, trop de requêtes) :
# la tâche Celery réessaie. Reconnues par le nom de la classe, pour ne pas dépendre de la bibliothèque.


@register_connector("test")
class TestConnector(BaseConnector):
    """
    Simulation d'une source distante pour test.

    """
    # Catalogue distant
    has_catalog = True

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    @property
    def max_bytes(self) -> int:
        return int(self.config.get("max_file_mb", DEFAULT_MAX_MB)) * 1024 * 1024
        
    @property
    def script_from_source(self) -> bool:
        """
        Script fourni par la source si disponible.
        True : le script est fourni directment par la source si demandé
        False : la source ne fournit pas de script, ou elle le fournit 
            mais on n'entient pas compte. Il devra être extrait avec extractor
        """
        return bool(self.config.get("script_from_source", True))

    @property
    def allow_private_hosts(self) -> bool:
        return bool(self.config.get("allow_private_hosts", False))

    # ------------------------------------------------------------------
    # Lecture des fichiers test
    # ------------------------------------------------------------------
    def read_pdfs(self, dir_target: str = "database", with_script: bool = False) -> list[dict]:
        """
        Lit tous les fichiers PDF d'un dossier et retourne leurs métadonnées et pages.
        Si with_script = True : retourne aussi le script (optionnel)
        """
        logger.info("--------------------------------------")
        try:
            path = Path(__file__).resolve().parent # si depuis un .py
        except NameError:
            path = Path.cwd() # si depuis un .ipynb
        chemin_dossier = (path / dir_target.lstrip("/\\")).resolve()
        if not chemin_dossier.is_dir():
            return []
        resultats = []
        
        logger.info(f"withscript={with_script} / script_from_source={self.script_from_source}")

        # Parcourir tous les fichiers .pdf (insensible à la casse)
        for fichier in sorted(chemin_dossier.glob("*.pdf")):
            reader = PdfReader(fichier)
            
            suffix = fichier.suffix.lstrip(".").lower()
            spec = doctypes.from_extension(suffix)
            if spec is None:
                raise ValidationError(
                    f"Type de fichier non supporté : {suffix or 'sans extension'} "
                    f"(attendu : {self._supported_extensions()})."
                )
            doc_type = spec.key
            # if fichier.file.size > self.max_bytes:
            #     raise ValidationError(
            #         f"Fichier trop volumineux (maximum {self.max_bytes // (1024 * 1024)} Mo)."
            #     )
            
            # 1. Dictionnaire des métadonnées
            remote_document = RemoteDocument(
                external_id= fichier.name[:8],
                title= fichier.stem,
                doc_type= doc_type,
                category= "",    
                source_url= "",
                metadata={
                    "size": 0, 
                    "origin": "test", 
                    "page_count": len(reader.pages),
                    "original_filename": fichier.name,
                    },
                remote_hash= "",
                file_path= str(fichier.resolve()),  # chemin absolu
                script= []
            )
            # 2. Liste de dictionnaires par page
            # if with_script and self.script_from_source:
            if False:
                script = [
                    Segment(
                        page=i,
                        text=(page.extract_text() or "")
                    )
                    for i, page in enumerate(reader.pages, start=1)
                ]
                logger.info("Enregistrement des scripts:")    
                remote_document = replace(remote_document, script = script)
            resultats.append(remote_document)
        logger.info("Résultats des scripts:")    
        for r in resultats:
            logger.info(f"r.script=\n\t{[[seg.page, seg.text[:15] ] for seg in r.script[:3]]}")
        return resultats

    def read_pdf(self, document:CorpusDocument, dir_target:str = "database") -> list[Segment]:
        logger.info("--------------------------------------")
        path = Path(__file__).resolve().parent # si depuis un .py
        chemin_dossier = (path / dir_target.lstrip("/\\")).resolve()
        if not chemin_dossier.is_dir():
            return False
        external_id = document.external_id
        for fichier in sorted(chemin_dossier.glob("*.pdf")):
            if fichier.is_file() and fichier.name.startswith(external_id):
                reader = PdfReader(fichier)
                script = [
                    Segment(
                        page=i,
                        # text=(page.extract_text() or "")
                        text="CCCCCCCCCCCCCCCCCCCCCC"
                    )
                    for i, page in enumerate(reader.pages, start=1)
                ]
        logger.info("Résultats du script:")    
        logger.info(f"script: {[[seg.page, seg.text[:15] ] for seg in script]}")
        return script
        # return script, str(fichier.resolve())
        
    # ------------------------------------------------------------------
    # Contrat BaseConnector
    # ------------------------------------------------------------------
    def check_access(self) -> None:
        """Rien à vérifier : pas d'API distante ni d'identifiants."""
        return None
    

    def list_documents(self,  with_script=None) -> list[RemoteDocument]:
        """Retourne le catalogue des documents :
        avec ou sans script."""
        dir_target = "database" # dossier des fichiers de test
        remote_documents = []
        pdf_rd = self.read_pdfs(dir_target, with_script)
        return pdf_rd
        

    def fetch(self, document:CorpusDocument) -> FetchedMaterial:
        """
        Fournit la matière brute d'un document déjà créé.
        Priorité au fichier conservé (`source_file`), puis à l'URL.
        Si `metadata["temporary"]` est vrai, l'appelant supprime le fichier
        une fois l'extraction terminée.
        """
        dir_target = "database" # dossier des fichiers de test
        logger.info(f"[connector_test.fetch] doctype={document.doc_type} / {doctypes.PDF.key}")
        
        if not self.script_from_source:
            return FetchedMaterial()
        
        if document.doc_type == doctypes.PDF.key:
            script = self.read_pdf(document, dir_target) 
            logger.info(f"[connector_test.fetch] len(script)={len(script)}")
            # path = document.source_file  
        
        return FetchedMaterial(
            file_path=None,
            script=script,
            mime_type="",
            metadata={},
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
        with_script: bool = False,
    ) -> RemoteDocument:
        """
        Valide l'entrée et renvoie un `RemoteDocument`.
        Lève `ValidationError` (affichable dans le formulaire).

        `with_script` = false : pas de script (synchro rapide)
        `with_script` = True : l'utilisateur demande le script
        Si `script_from_source` = True -> la source est capable de donner le script.
        Si `script_from_source` = False -> la source ne donne pas de script, on passera par 
        l'extractor

        L'`external_id` dérive du contenu ou de l'URL : importer deux fois le
        même fichier ou la même URL ne crée pas de doublon.
        """
        url = (url or "").strip()
        if bool(uploaded_file) == bool(url):
            raise ValidationError("Fournir un fichier ou une URL (un seul des deux).")

        level = access_level or self.config.get("access_level", "admin")
        # with_script = self.script_from_source if with_script is None else with_script
        
        
        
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
        script = None
        if with_script and self.script_from_source:
            script = self._script_from_upload(uploaded_file, spec)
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
        print("url: ", url)
        material = FetchedMaterial(url=url)

        if is_youtube_url(url):
            doc_type = doctypes.YOUTUBE.key
            print("material.url: ", material.url)
            print("doc_type: ", doc_type)
            extractor = get_extractor_class(doc_type)()      
            material = extractor.video_id_extractor(material)
            material, _ = extractor.metainfo_extractor(material)
            external_id = f"yt:{material.metadata.get("video_id")}"
            title = material.metadata.get("title", "")
            video_id = material.metadata.get("video_id")
            duration = material.metadata.get("duration", 0)
            file_path = None
            script = None
            if with_script and self.script_from_source:
                print(">>> script demandé")
                script = self._script_from_url(extractor, material)
                # script = self._extract_file(url, doc_type)
            else:
                print(">>> script NON demandé")
                
        else:
            doc_type = self._detect_type_from_url(url)
            extractor = get_extractor_class(doc_type)()
            external_id = "url:" + hashlib.sha1(url.encode()).hexdigest()
            title = Path(urlparse(url).path).stem or urlparse(url).hostname
            # script = self._script_from_url(url, doc_type) if with_script else None
            # Téléchargé UNE fois : on en lit le script ET on garde le fichier (voir RemoteDocument.file_path).
            file_path, script = self._download_and_script(extractor, material, with_script)
            video_id = None
            duration = None
        
        return RemoteDocument(
            external_id=external_id,
            title=title.strip(),
            doc_type=doc_type,
            category=category,
            source_url=url,
            metadata={
                "origin": "manual", 
                "video_id": video_id,
                "duration": duration,  
                },
            access_level=level,
            remote_updated_at=None,
            remote_hash="",  # contenu inconnu avant le téléchargement
            script=script,  
            file_path=file_path,
        )
        
    #-------------    
    # @staticmethod
    # def _extract_file(path: Path, doc_type: str) -> list[Segment]:
    #     """Texte d'un fichier local : l'extracteur générique du type (pdf, txt, md...)."""
    #     return get_extractor_class(doc_type)().extract(FetchedMaterial(file_path=path))

    # @staticmethod
    # def _extract_file(extractor, material) -> list[Segment]:
    #     """Texte d'un fichier local : l'extracteur générique du type (pdf, txt, md...)."""
    #     return extractor.script_extractor(material)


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
            extractor = get_extractor_class(spec.key)()
            material = FetchedMaterial(file_path=path)
            try:
                return extractor.script_extractor(material)
            finally:
                path.unlink(missing_ok=True)
                uploaded_file.seek(0)          # le fichier doit rester lisible pour l'enregistrement
        return self._quiet(produce, uploaded_file.name)

    def _script_from_url(self, extractor, material):
        url = material.url
        def produce():
            path, _, _ = self._download(url, extractor.doc_type)
            material.file_path = path
            try:
                return extractor.script_extractor(material)
            finally:
                path.unlink(missing_ok=True)
        return self._quiet(produce, url)

    # def _download_and_script(self, url, doc_type, with_script):
    # def _download_and_script(self, url, doc-type, with_script):
    def _download_and_script(self, extractor, material, with_script):
        """
        Télécharge le fichier de l'URL une seule fois, en lit le script, et GARDE le fichier : il est
        renvoyé (temporaire) pour que l'appelant le conserve dans `source_file`, puis le supprime.
        Sans cela, le lecteur n'aurait aucun fichier à afficher.
        Un échec n'empêche jamais l'ajout : téléchargement impossible -> (None, None) ; lecture
        impossible -> (fichier, None) ; le script sera obtenu plus tard (`add_script`).
        """
        url = material.url
        try:
            path, _, _ = self._download(url, extractor.doc_type)
            material.file_path = path
        except Exception as exc:
            logger.warning("Téléchargement impossible à l'ajout (%s) : %s", url, exc)
            return None, None
        if with_script and self.script_from_source:
            return path, self._quiet(lambda: extractor.script_extractor(material), url)
        else:
            return path, None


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

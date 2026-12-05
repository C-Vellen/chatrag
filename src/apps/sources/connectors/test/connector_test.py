"""
sources/connectors/test/connector_test.py

Connecteur test de synchronisation d'une source
"""
import hashlib
import ipaddress
import logging
import mimetypes
import socket
from pathlib import Path
from urllib.parse import urljoin, urlparse
from dataclasses import replace
from pypdf import PdfReader
import requests

from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError

from ingest import doctypes
from ingest.models import CorpusDocument
from sources.connectors.base import BaseConnector
from sources.exceptions import RemoteUnavailable
from sources.registry import register_connector
from sources.schemas import FetchedMaterial, RemoteDocument, Segment

logger = logging.getLogger(__name__)

DEFAULT_MAX_MB = 50
MAX_REDIRECTS = 5
TIMEOUT = (5, 30)  # (connexion, lecture) en secondes
HEADERS = {"User-Agent": "rag-ingest/1.0"}
REDIRECT_CODES = {301, 302, 303, 307, 308}
# Erreurs de l'API de transcription qui passent d'elles-mêmes (blocage temporaire, trop de requêtes) :
# la tâche Celery réessaie. Reconnues par le nom de la classe, pour ne pas dépendre de la bibliothèque.
AUTHORIZED_EXTENSIONS = {".pdf", ".txt", ".docx", ".md"}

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
        
        logger.info(f"chemin dossier: {chemin_dossier}")
        logger.info(f"withscript={with_script} / script_from_source={self.script_from_source}")

        # Parcourir tous les fichiers .pdf (insensible à la casse)
        #-------------------------------------------------------------------------
        # for fichier in sorted(chemin_dossier.glob("*.pdf")):
        #     reader = PdfReader(fichier)
            
        #     suffix = fichier.suffix.lstrip(".").lower()
        #     spec = doctypes.from_extension(suffix)
        #     if spec is None:
        #         raise ValidationError(
        #             f"Type de fichier non supporté : {suffix or 'sans extension'} "
        #             f"(attendu : {self._supported_extensions()})."
        #         )
        #     doc_type = spec.key
            # if fichier.file.size > self.max_bytes:
            #     raise ValidationError(
            #         f"Fichier trop volumineux (maximum {self.max_bytes // (1024 * 1024)} Mo)."
            #     )
            
        #-------------------------------------------------------------------------
        for file in sorted(chemin_dossier.iterdir()):
            logger.info("file:")
            logger.info(f"file: {file.name}")
            if not file.is_file():
                continue
            suffix = file.suffix.lstrip(".").lower()
            logger.info(f"suffix: {suffix}")
            spec = doctypes.from_extension(suffix)
            logger.info(f"spec: {spec}")
            
            if spec is None:
                raise ValidationError(
                    f"Type de fichier non supporté : {suffix or 'sans extension'} "
                    f"(attendu : {self._supported_extensions()})."
                )
            doc_type = spec.key
            reader = PdfReader(file)
            # Détection automatique du type MIME (ex: 'application/pdf', 'text/plain', etc.)
            content_type, _ = mimetypes.guess_type(file)
            if content_type is None:
                content_type = "application/octet-stream"  # Type binaire générique par défaut

            uploaded_file = SimpleUploadedFile(
                name=file.name,
                content=file.read_bytes(),
                content_type=content_type,
            )  
            if uploaded_file.size > self.max_bytes:
                logging.info(f"uploaded_file.size size trop gros: {uploaded_file.size}")
                raise ValidationError(
                    f"Fichier trop volumineux (maximum {self.max_bytes // (1024 * 1024)} Mo)."
                )
            logging.info(f"uploaded_file.size size OK: {uploaded_file.size}")
            
            digest = self._hash_upload(uploaded_file, spec)
            logging.info(f"digest: {digest}")
            logging.info(f"digest: {str(file.resolve())}")
            
        #-------------------------------------------------------------------------
            
            # 1. Dictionnaire des métadonnées
            remote_document = RemoteDocument(
                external_id= file.name[:8],
                title= file.stem,
                doc_type= doc_type,
                category= "",    
                source_url= "",
                metadata={
                    "size": 0, 
                    "origin": "test", 
                    "page_count": len(reader.pages),
                    "original_filename": file.name,
                    },
                remote_updated_at= timezone.now(),
                remote_hash= digest,
                file_path= str(file.resolve()),  # chemin absolu
                script= []
            )
            logging.info(f"remote_document: {remote_document}")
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
                        text=(page.extract_text() or "")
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
    
    
    @staticmethod
    def _supported_extensions() -> str:
        return ", ".join(ext for s in doctypes.all_types() for ext in s.extensions)



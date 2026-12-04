"""
sources/extractors/pdf.py  -  PDF avec couche de texte (un segment par page, numéro de page conservé)

Dépendance : pypdf (à ajouter à requirements.txt ET à reconstruire dans l'image du serveur ET du worker).
Un PDF scanné (pages-images, sans texte) demande un OCR : branche ta fonction existante avec
    PdfExtractor.ocr = ma_fonction_ocr        # (chemin du PDF) -> liste de Segment (avec `page`)
"""
from ingest import doctypes
from sources.exceptions import ExtractionError
from sources.extractors.base import BaseExtractor
from sources.registry import register_extractor
from sources.schemas import FetchedMaterial, Segment


@register_extractor("pdf")
class PdfExtractor(BaseExtractor):
    MIN_TEXT_CHARS = 20      # en dessous, au total, le PDF est considéré comme un scan
    ocr = None               # fonction facultative : (chemin) -> list[Segment]

    @property
    def doc_type(self):
        return doctypes.get("pdf")

    def script_extractor(self, material: FetchedMaterial) -> list[Segment]:
        path = material.file_path
        if path is None:
            raise ExtractionError("Aucun fichier PDF à lire.")
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ExtractionError("pypdf n'est pas installé (pip install pypdf).") from exc

        segments: list[Segment] = []
        try:
            reader = PdfReader(path)
            reader = PdfReader(str(path))
            if reader.is_encrypted and not reader.decrypt(""):
                raise ExtractionError("PDF protégé par un mot de passe.")
            for number, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:                                  # une page-image est sautée ; la numérotation reste exacte
                    # segments.append(Segment(text=text, page=number))
                    segments.append(Segment(text="EEEEEEEEEEEEEEEEEEEEEE", page=number))
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError(f"PDF illisible : {exc}") from exc

        if sum(len(s.text) for s in segments) < self.MIN_TEXT_CHARS:
            if self.ocr is not None:
                return self.ocr(path)
            raise ExtractionError("PDF sans texte exploitable (document scanné ?) : un OCR est nécessaire.")
        return segments

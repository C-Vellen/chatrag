"""
sources/extractors/text.py  -  fichiers texte (txt) et Markdown (md)
"""
import re
from pathlib import Path

from ingest import doctypes
from sources.exceptions import ExtractionError
from sources.extractors.base import BaseExtractor
from sources.registry import register_extractor
from sources.schemas import FetchedMaterial, Segment


def read_text(path: Path) -> str:
    """Contenu du fichier : UTF-8 (avec ou sans BOM), sinon Windows-1252 (fichiers français anciens)."""
    if path is None:
        raise ExtractionError("Aucun fichier à lire.")
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ExtractionError(f"Fichier illisible : {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


@register_extractor("txt")
class TextExtractor(BaseExtractor):
    """Un segment par paragraphe (blocs séparés par une ligne vide)."""
    
    @property
    def doc_type(self):
        return doctypes.get("txt")

    def script_extractor(self, material: FetchedMaterial) -> list[Segment]:
        text = read_text(material.file_path)
        segments = [Segment(text=block.strip()) for block in re.split(r"\n\s*\n", text) if block.strip()]
        if not segments:
            raise ExtractionError("Le fichier texte est vide.")
        return segments


HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


@register_extractor("md")
class MarkdownExtractor(BaseExtractor):
    """
    Un segment par paragraphe, avec sa section (`Titre > Sous-titre`). Un titre est aussi un segment :
    ses mots servent à la recherche. Les blocs de code (``` ou ~~~) restent d'un seul tenant, et un
    en-tête YAML (--- ... ---) en début de fichier est ignoré.
    """
    @property
    def doc_type(self):
        return doctypes.get("md")

    def script_extractor(self, material: FetchedMaterial) -> list[Segment]:
        lines = read_text(material.file_path).split("\n")
        if lines and lines[0].strip() == "---":                     # en-tête YAML
            for index in range(1, len(lines)):
                if lines[index].strip() in ("---", "..."):
                    lines = lines[index + 1:]
                    break

        segments: list[Segment] = []
        buffer: list[str] = []
        trail: list[tuple[int, str]] = []                           # (niveau, titre) des titres ouverts
        in_fence = False

        def section() -> str:
            return " > ".join(title for _, title in trail)

        def flush():
            paragraph = "\n".join(buffer).strip()
            if paragraph:
                segments.append(Segment(text=paragraph, section=section()))
            buffer.clear()

        for line in lines:
            if FENCE.match(line):
                in_fence = not in_fence
                buffer.append(line)
                continue
            if in_fence:
                buffer.append(line)
                continue
            heading = HEADING.match(line)
            if heading:
                flush()
                level, title = len(heading.group(1)), heading.group(2).strip()
                while trail and trail[-1][0] >= level:
                    trail.pop()
                trail.append((level, title))
                segments.append(Segment(text=title, section=section()))
            elif not line.strip():
                flush()
            else:
                buffer.append(line)
        flush()

        if not segments:
            raise ExtractionError("Le fichier Markdown est vide.")
        return segments

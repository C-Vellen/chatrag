"""
ingest/doctypes.py

Registre des types de documents : SEUL endroit qui connaît la liste des types,
leurs caractéristiques et ce dont leur lecteur a besoin (vignette, lien
d'ouverture à une position). Aucune dépendance à Django ni aux autres apps :
`ingest`, `sources` et `ingest_admin` peuvent tous l'importer.

Règle d'usage : ne jamais écrire `if doc.doc_type == "yt"` ailleurs.
  - tester une CAPACITÉ :        if doc.kind.has_timestamps:
  - demander au type :           doc.thumbnail_url, doc.viewer_data(position)
  - ou comparer à la constante : doc.kind is doctypes.YOUTUBE
Une capacité reste vraie si on ajoute plus tard Vimeo ou un fichier audio ;
une comparaison de texte, non.

Ajouter un type = un `register(DocTypeSpec(...))` ci-dessous, son extracteur
(sources/extractors/) et, si besoin, un template de lecteur (ingest_admin).
Les clés ("yt", "pdf"...) sont stockées en base et dans les métadonnées des
chunks : ne jamais les renommer (changer le `label` suffit pour l'affichage).

Une « position » est un dictionnaire, tel que stocké dans les métadonnées d'un
chunk. Vocabulaire commun (POSITION_KEYS) :
    vidéo : {"start": secondes, "end": secondes}
    pdf   : {"page": numéro}
    texte : {"char_start": i, "char_end": j}   index dans le TEXTE DU SCRIPT
            (`CorpusDocument.script_text`) : le chunking et le lecteur doivent
            travailler sur ce même texte, sinon le surlignage est décalé.
Le chunker n'a pas à tester le type : `doc.kind.chunk_position(...)` ne garde que
les clés qui ont un sens. À l'affichage, les clés inutiles sont ignorées : on
peut passer `chunk_meta` tel quel.

Les fonctions de ce module lisent des attributs du document (`source_url`,
`external_id`, `file_url`) sans importer le modèle.
"""
from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
from django.urls import reverse

from ingest.youtube import extract_youtube_id

# Clés d'une position dans les métadonnées d'un chunk (voir la docstring du module).
POSITION_KEYS = ("start", "end", "page", "char_start", "char_end")


logger = logging.getLogger(__name__)

# ----------------------------------------------------------------------
# Positions
# ----------------------------------------------------------------------
def _int_or_none(value, minimum: int):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if number >= minimum else None


def _start(position: Mapping | None) -> int | None:
    """Début en secondes (entier), ou None."""
    return _int_or_none((position or {}).get("start"), minimum=0)


def _end(position: Mapping | None, start: int | None) -> int | None:
    """Fin en secondes (entier), ou None. Ignorée si elle n'est pas postérieure au début."""
    end = _int_or_none((position or {}).get("end"), minimum=1)
    return end if end is not None and (start is None or end > start) else None


def _span(position: Mapping | None) -> tuple[int | None, int | None]:
    """Intervalle de caractères (début, fin) dans le texte du script, ou (None, None)."""
    start = _int_or_none((position or {}).get("char_start"), minimum=0)
    end = _int_or_none((position or {}).get("char_end"), minimum=1)
    if start is None or end is None or end <= start:
        return None, None
    return start, end


def _page(position: Mapping | None) -> int | None:
    """Numéro de page (à partir de 1), ou None."""
    return _int_or_none((position or {}).get("page"), minimum=1)

def format_time(seconds):
    """Transforme des secondes (ex: 75.5) en chaîne lisible (ex: '01:15')"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)

    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"

# ----------------------------------------------------------------------
# Comportements par défaut et spécifiques (fonctions pures)
# ----------------------------------------------------------------------
def _no_thumbnail(doc) -> str:
    return ""


def _get_file_url(chunk_meta) -> str:
    """
    URL du document d'origine d'un chunk, "" s'il n'y en a pas. Passe par une vue qui vérifie
    `access_level` (docviewer) : jamais MEDIA_URL, qui n'a pas de contrôle d'accès.
    Exige `path("docviewer/", include("docviewer.urls"))` dans les URL du projet.
    """
    if chunk_meta.get("source_file"):
        return reverse("docviewer:file", args=[chunk_meta.get("document_id")]) if chunk_meta.get("source_file") else ""
    else:
        return chunk_meta.get("source_url")


def _file_data(doc, position) -> dict:
    """
    Lecture d'un texte (txt, md), sans pagination.
    `text_url` sert le TEXTE DU SCRIPT : c'est dans ce texte que `char_start` et
    `char_end` (position d'un chunk) sont valables. `file_url` sert le fichier
    d'origine tel quel : les positions n'y sont pas garanties.
    """
    url = doc.file_url
    char_start, char_end = _span(position)
    size = doc.metadata.get("size")
    return {
        "file_url": url,
        "text_url": getattr(doc, "text_url", ""),
        "url": url,
        "paginated": False,
        "char_start": char_start,
        "char_end": char_end,
        "size": size
    }


def _pdf_data(doc, position) -> dict:
    """Lecture d'un PDF conservé, avec pagination (`#page=N` ouvre à la bonne page)."""
    page = _page(position)
    url = doc.file_url
    return {
        "file_url": url,
        "page": page,
        "page_count": _int_or_none((doc.metadata or {}).get("page_count"), minimum=1),
        "paginated": True,
        "url": f"{url}#page={page}" if url and page else url,
    }


def _youtube_id(doc) -> str:
    """
    Identifiant de la vidéo : lu dans `source_url` (toujours renseignée pour une
    vidéo). Repli sur `external_id` ("yt:<id>", format de l'import manuel).
    """
    video_id = extract_youtube_id(doc.source_url or "")
    external_id = doc.external_id or ""
    if not video_id and external_id.startswith("yt:"):
        video_id = extract_youtube_id(f"https://youtu.be/{external_id[3:]}")
    return video_id


def _youtube_thumbnail(doc) -> str:
    video_id = _youtube_id(doc)
    return f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg" if video_id else ""


def _youtube_data(doc, position) -> dict:
    """
    Les liens sont reconstruits à partir de l'identifiant : ils restent propres
    même si `source_url` contient déjà un `?t=` ou un paramètre de liste de lecture.
    """
    video_id = _youtube_id(doc)
    start = _start(position)
    end = _end(position, start)
    # Durée totale : donnée par la source (metadata["duration"]) ou, à défaut,
    # déduite du script par `save_script`.
    duration = _int_or_none((doc.metadata or {}).get("duration"), minimum=1)
    if not video_id:
        return {"video_id": "", "start": start, "end": end, "duration": duration,
                "url": "", "embed_url": "", "thumbnail_fallback": ""}

    params = [f"{name}={value}" for name, value in (("start", start), ("end", end)) if value]
    return {
        "video_id": video_id,
        "start": start,
        "end": end,
        "duration": duration,
        "url": f"https://www.youtube.com/watch?v={video_id}" + (f"&t={start}s" if start else ""),
        "embed_url": f"https://www.youtube.com/embed/{video_id}" + (f"?{'&'.join(params)}" if params else ""),
        # maxresdefault n'existe pas pour toutes les vidéos : hqdefault, si.
        "thumbnail_fallback": f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
    }

def extensions():
    """rtourne la liste de toutes les extensions possibles ['.pdf', '.txt', ...]"""
    return [ext for e in _REGISTRY.values() for ext in e.extensions]


# ----------------------------------------------------------------------
# Spécification d'un type
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class DocTypeSpec:
    key: str                                  # valeur stockée en base (stable)
    label: str                                # texte affiché (modifiable)
    extensions: tuple[str, ...] = ()          # extensions de fichier reconnues
    content_types: tuple[str, ...] = ()       # types MIME reconnus (téléchargement)
    magic: bytes = b""                        # début attendu du fichier (contrôle de signature)
    has_file: bool = True                     # un fichier d'origine existe (sinon : source_url obligatoire)
    has_timestamps: bool = False              # script horodaté (vidéo, audio)
    has_pages: bool = False                   # positions par numéro de page
    viewer: str = "text"                      # clé du lecteur (template et JS)
    icon: str = "ingest_admin/icons/file.svg"  # icône de la liste (chemin pour {% static %})
    thumbnail_fn: Callable = _no_thumbnail    # (doc) -> URL de vignette, ou ""
    describe_fn: Callable = _file_data        # (doc, position) -> données du lecteur

    @property
    def suffix(self) -> str:
        """Extension par défaut, pour nommer un fichier temporaire."""
        return self.extensions[0] if self.extensions else ""

    def thumbnail_url(self, doc) -> str:
        """URL de la vignette, ou "" si ce type n'en a pas (ou si elle est introuvable)."""
        return self.thumbnail_fn(doc)

    def viewer_data(self, doc, position: Mapping | None = None) -> dict:
        """Tout ce dont le lecteur a besoin pour afficher un document; la clé "viewer" désigne le lecteur à utiliser."""
        return {
            # Clés communes à TOUS les types (le JavaScript peut les lire sans test) :
            "viewer": self.viewer,
            "title": doc.title,
            "thumbnail": self.thumbnail_url(doc),      # "" si le type n'en a pas
            # Clés propres au type (durée, pages, lien...). Elles peuvent compléter
            # ou remplacer les clés communes ci-dessus.
            **self.describe_fn(doc, position),
        }
        
    def chunkviewer_data(self, chunk_meta) -> dict:
        """Tout ce dont le lecteur a besoin pour afficher un chunk"""
        video_id = chunk_meta.get("video_id")
        logger.info(f"char_start, char_end: {chunk_meta.get("start_index")}, {chunk_meta.get("end_index")}")
        return {
            # Clés communes à TOUS les types (le JavaScript peut les lire sans test) :
            "viewer":           self.viewer,
            "title":            chunk_meta.get("title"),
            "url":              chunk_meta.get("source_url"), 
            "file":             _get_file_url(chunk_meta), 
            "video_id":         chunk_meta.get("video_id"),
            "thumbnail":        f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg",
            "duration":         chunk_meta.get("duration"),
            "size":             chunk_meta.get("size"), 
            "char_start":       chunk_meta.get("start_index"),
            "char_end":         chunk_meta.get("end_index"),
            "page":             chunk_meta.get("page"),
            "page_count":       chunk_meta.get("page_count"),
            "page_ratio_start": chunk_meta.get("page_ratio_start"),
            "page_ratio_end":   chunk_meta.get("page_ratio_end"),
            "start":            chunk_meta.get("start_time"),
            "end":              chunk_meta.get("end_time"),
            # Clés propres au type (durée, pages, lien...). Elles peuvent compléter
            # ou remplacer les clés communes ci-dessus.
            # **self.describe_fn(doc, position),
        }
        

    def open_url(self, doc, position: Mapping | None = None) -> str:
        """Lien qui ouvre le document à la position donnée (citations, résultats)."""
        return self.viewer_data(doc, position).get("url", "")

    def chunk_position(self, *, start=None, end=None, page=None,
                       char_start=None, char_end=None) -> dict:
        """
        Position à enregistrer dans les métadonnées d'un chunk : ne garde que les
        clés qui ont un sens pour ce type. Le chunker passe tout ce qu'il connaît.
        """
        if self.has_timestamps:
            values = {"start": start, "end": end}
        elif self.has_pages:
            values = {"page": page}
        else:
            values = {"char_start": char_start, "char_end": char_end}
        return {key: value for key, value in values.items() if value is not None}

    def get_position(self, chunk_meta):
        if self.has_timestamps:
            return f"de {format_time(chunk_meta.get("start_time"))} à {format_time(chunk_meta.get("end_time"))}"
        elif self.has_pages:
            return f"page: {chunk_meta.get("page")}"
        else:
            return f"Index: {chunk_meta.get("start_index")} à {chunk_meta.get("end_index")}"
# ----------------------------------------------------------------------
# Registre
# ----------------------------------------------------------------------
_REGISTRY: dict[str, DocTypeSpec] = {}


def register(spec: DocTypeSpec) -> DocTypeSpec:
    """Déclare un type. Refuse une clé ou une extension déjà prise."""
    if spec.key in _REGISTRY:
        raise ValueError(f"Type de document '{spec.key}' déjà déclaré.")
    for ext in spec.extensions:
        other = from_extension(ext)
        if other is not None:
            raise ValueError(
                f"Extension '{ext}' déjà utilisée par le type '{other.key}'."
            )
    _REGISTRY[spec.key] = spec
    return spec


def get(key: str) -> DocTypeSpec:
    """
    Spécification d'un type. Pour une clé inconnue (type retiré du code mais
    encore en base), renvoie une spécification générique : un template ou une
    vue n'a jamais d'exception à gérer.
    """
    return _REGISTRY.get(key) or DocTypeSpec(key=key, label=key or "?", viewer="default")


def all_types() -> list[DocTypeSpec]:
    return list(_REGISTRY.values())


def is_known(key: str) -> bool:
    return key in _REGISTRY


def choices() -> list[tuple[str, str]]:
    """Pour `CorpusDocument.doc_type` (choices) et les listes déroulantes de filtre."""
    return [(s.key, s.label) for s in _REGISTRY.values()]


def from_extension(ext: str) -> DocTypeSpec | None:
    ext = ext.lower()
    if ext and not ext.startswith("."):
        ext = "." + ext
    return next((s for s in _REGISTRY.values() if ext in s.extensions), None)


def from_content_type(content_type: str) -> DocTypeSpec | None:
    ct = content_type.split(";")[0].strip().lower()
    return next((s for s in _REGISTRY.values() if ct in s.content_types), None)




# ----------------------------------------------------------------------
# Types disponibles
# ----------------------------------------------------------------------
PDF = register(DocTypeSpec(
    key="pdf", label="PDF",
    extensions=(".pdf",), content_types=("application/pdf",), magic=b"%PDF-",
    has_pages=True, viewer="pdf", icon="docviewer/icons/pdf.svg", describe_fn=_pdf_data,
))
TEXT = register(DocTypeSpec(
    key="txt", label="Texte",
    extensions=(".txt",), content_types=("text/plain",),
    viewer="text", icon="docviewer/icons/text.svg",
))
MARKDOWN = register(DocTypeSpec(
    key="md", label="Markdown",
    extensions=(".md", ".markdown"),
    content_types=("text/markdown", "text/x-markdown"),
    viewer="markdown", icon="docviewer/icons/markdown.svg",
))
YOUTUBE = register(DocTypeSpec(
    key="yt", label="Vidéo YouTube",
    has_file=False, has_timestamps=True, viewer="youtube", icon="docviewer/icons/youtube.svg",
    thumbnail_fn=_youtube_thumbnail, describe_fn=_youtube_data,
))

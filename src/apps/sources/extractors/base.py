"""
sources/extractors/base.py

Contrat d'un extracteur : transformer la matière brute d'un document (fichier local) en script,
c'est-à-dire en segments avec leur position (page, section). Générique : aucune référence à un client.
"""
from abc import ABC, abstractmethod

from sources.schemas import FetchedMaterial, Segment


class BaseExtractor(ABC):
    
    @abstractmethod
    def script_extractor(self, material: FetchedMaterial) -> list[Segment]:
        """
        Lit `material.file_path` ou `material.url` et renvoie les metadonnées et les segments, dans l'ordre du document.
        Lève `sources.exceptions.ExtractionError` (message lisible : il s'affiche dans l'interface)
        si le fichier est illisible ou sans texte.
        """
        return None
"""
sources/connectors/base.py

Contrat que tout connecteur doit respecter.

Une instance de connecteur = un accès configuré à UNE base documentaire,
c'est-à-dire une classe + une ligne `Source`. La classe sait parler à un type
d'API ; la `Source` fournit l'URL, la référence des identifiants et la config.

Règles pour les classes filles :
  - ne jamais lire ni écrire de modèle Django (hors `self.source`) ;
  - ne jamais appeler les extracteurs : `fetch` renvoie la matière brute,
    c'est le service qui décide d'extraire ou non ;
  - traduire le format du client vers `RemoteDocument` / `Segment`
    (fonctions pures dans `mapping.py`) ;
  - lever les exceptions de `sources.exceptions`.
"""
import os
from abc import ABC, abstractmethod
from collections.abc import Iterable
from src.config import env
from sources.exceptions import AuthenticationError
from sources.schemas import FetchedMaterial, RemoteDocument


class BaseConnector(ABC):
    # Faux pour un connecteur sans catalogue distant (import manuel) :
    # `update_source` l'ignore et ne marque jamais ses documents « disparus ».
    has_catalog = True

    def __init__(self, source):
        self.source = source                    # ingest.models.Source
        self.config = source.config or {}
        self.base_url = source.base_url or ""

    def __repr__(self) -> str:
        return f"<{type(self).__name__} source={self.source.pk}>"

    # ------------------------------------------------------------------
    # Méthodes optionnelles (comportement par défaut : ne rien faire)
    # ------------------------------------------------------------------
    def validate_config(self) -> None:
        """Contrôle `source.config` ; lève `django.core.exceptions.ValidationError`."""
        return None

    def check_access(self) -> None:
        """Teste les identifiants et la joignabilité ; lève AuthenticationError ou RemoteUnavailable."""
        return None

    def get_secret(self, ref: str | None = None) -> str:
        """
        Lit un secret dans l'environnement. `ref` vaut par défaut
        `source.credentials_ref` (nom de la variable d'environnement).
        """
        name = ref or self.source.credentials_ref
        if not name:
            raise AuthenticationError("Aucune référence d'identifiants configurée.")
        # value = os.environ.get(name)
        value = getattr(env, name, None)
        if not value:
            raise AuthenticationError(f"Variable d'environnement '{name}' absente.")
        return value

    # ------------------------------------------------------------------
    # Méthodes obligatoires
    # ------------------------------------------------------------------
    @abstractmethod
    def list_documents(self, with_script=None) -> Iterable[RemoteDocument]:
        """
        Renvoie le catalogue de la base documentaire.

        - 2 cas :
        1/ list_documents fournit le script : le script sera retourné dans chaque
        remote_document si with_script=True et source.config["script_from_source"] = True
        2/ list_documents ne fournit pas de script. A fournir par fetch ou extractor.
        - Ne filtre jamais sur ce qui existe déjà dans notre base : c'est le
          rôle de `upsert_documents`.
        """

    @abstractmethod
    def fetch(self, document) -> FetchedMaterial:
        """
        Récupère la matière brute d'un document (`ingest.models.CorpusDocument`) :
        fichier téléchargé, URL à transcrire, ou script fourni par
        l'API du client (dans `FetchedMaterial.script`).

        Lève `DocumentNotFound` si le document a disparu de la source.
        """        
        

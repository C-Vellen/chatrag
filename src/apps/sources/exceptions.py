ConnectorNotFound = "Erreur connexion"
ExtractionError = "Erreur extraction"
DocumentNotFound = "Document introuvable"
RemoteUnavailable = "Source distante non disponible"


"""
sources/exceptions.py

Erreurs typées : elles permettent de décider quoi faire (réessayer, marquer
le document en erreur, prévenir l'administrateur).
"""


class SourceError(Exception):
    """Classe mère de toutes les erreurs de l'app sources."""


class ConnectorNotFound(SourceError):
    """`Source.connector_type` ne correspond à aucun connecteur du registre."""


class AuthenticationError(SourceError):
    """Identifiants absents ou refusés par la base documentaire."""


class RemoteUnavailable(SourceError):
    """API distante indisponible ou en erreur : l'opération peut être réessayée."""


class DocumentNotFound(SourceError):
    """Le document n'existe plus à la source (supprimé, privé, fichier manquant)."""


class ExtractionError(SourceError):
    """Échec d'extraction du texte, d'OCR ou de transcription."""
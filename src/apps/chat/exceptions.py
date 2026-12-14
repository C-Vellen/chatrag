"""
sources/exceptions.py

Erreurs typées : elles permettent de décider quoi faire (réessayer, marquer
le document en erreur, prévenir l'administrateur).
"""


class ChatError(Exception):
    """Classe mère de toutes les erreurs de l'app chat."""


class ModelNotFound(ChatError):
    """`Modèle (model_id) introuvable."""

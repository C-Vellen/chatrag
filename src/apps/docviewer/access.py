"""
docviewer/access.py

Qui peut voir quel document. UN seul endroit pour la règle : les vues de fichiers,
la résolution des citations du chat et la protection de
l'app d'administration doivent tous l'utiliser.

Trois profils (à adapter : `is_administrator`, `is_subscriber`) :
    administrateur : tous les documents (ingest_admin, chat, tests de retrieval)
    abonné         : documents "public" et "subscribers"
    autre/anonyme  : documents "public"
"""
from django.contrib.auth.decorators import user_passes_test

from ingest.models import CorpusDocument

Level = CorpusDocument.AccessLevel


def is_administrator(user) -> bool:
    """
    À ADAPTER si « administrateur » ne signifie pas `is_staff` (groupe, permission...).
    Exemple : `user.has_perm("ingest.manage_corpus")`.
    """
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_staff", False))


def is_subscriber(user) -> bool:
    """
    À ADAPTER à ton modèle d'abonnement (attribut, groupe, relation...).
    Exemples : `user.groups.filter(name="abonnés").exists()`, `user.profile.is_subscriber`.
    """
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_subscriber", False))


def allowed_levels(user) -> set[str]:
    """Niveaux d'accès (`access_level`) que cet utilisateur peut consulter."""
    levels = {Level.PUBLIC.value}
    if not getattr(user, "is_authenticated", False):
        return levels                  # anonyme : jamais d'appel à is_administrator / is_subscriber
    if is_administrator(user):
        return {level.value for level in Level}
    if is_subscriber(user):
        levels.add(Level.SUBSCRIBERS.value)
    return levels


def can_view(user, document) -> bool:
    return document.access_level in allowed_levels(user)


def retrieval_filter(user) -> dict:
    """
    FACULTATIF, et à NE PAS utiliser dans la politique actuelle : les documents « interdits »
    ne sont pas confidentiels, ils peuvent alimenter le LLM ; seule leur EXISTENCE et leur
    CONSULTATION sont cachées (citations et vues, déjà filtrées par `allowed_levels`).
    À n'employer que si un jour certains documents ne doivent plus atteindre le LLM :
        search_kwargs={"k": 5, "filter": retrieval_filter(user)}
    Cela exigerait `access_level` dans les métadonnées des chunks, tenu à jour.
    """
    return {"access_level": {"$in": sorted(allowed_levels(user))}}


# Réserve une vue d'administration : redirige vers la connexion si l'utilisateur n'est
# pas administrateur. À appliquer à CHAQUE vue d'ingest_admin (ou via un middleware).
administrator_required = user_passes_test(is_administrator)

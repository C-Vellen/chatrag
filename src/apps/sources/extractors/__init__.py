"""
sources/extractors/__init__.py

Un extracteur par type de document (clé déclarée dans ingest/doctypes.py), enregistré par
`@register_extractor("clé")`. Un type sans extracteur échoue avec « extracteur 'xxx' inconnu ».

`load_all()` importe chaque fichier du dossier pour exécuter ces décorateurs ; il est appelé au
démarrage par `SourcesConfig.ready()` (sources/apps.py), comme pour les connecteurs :
    from sources.extractors import load_all as load_extractors; load_extractors()
Le worker Celery le fait aussi (il démarre Django) : il faut le REDÉMARRER après tout ajout ici.
"""

import importlib
import pkgutil


def load_all():
    """Importe chaque module du dossier extrators/ (donc exécute les @register)."""
    for module in pkgutil.walk_packages(__path__, prefix=__name__ + "."):
        importlib.import_module(module.name)









# import importlib
# from pathlib import Path

# _SKIP = {"__init__", "base"}


# def load_all():
#     for path in sorted(Path(__file__).parent.glob("*.py")):
#         if path.stem not in _SKIP:
#             importlib.import_module(f"{__name__}.{path.stem}")

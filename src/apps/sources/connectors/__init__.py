import importlib
import pkgutil


def load_all():
    """Importe chaque module du dossier connectors/ (donc exécute les @register)."""
    for module in pkgutil.walk_packages(__path__, prefix=__name__ + "."):
        importlib.import_module(module.name)
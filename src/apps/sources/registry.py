from sources.exceptions import ConnectorNotFound, ExtractionError


class Registry:
    """Dictionnaire nom -> classe, rempli par un décorateur."""

    def __init__(self, kind, error):
        self.kind = kind
        self.error = error
        self._items = {}

    def register(self, name):
        def decorator(cls):
            if name in self._items:
                raise ValueError(f"{self.kind} '{name}' déjà enregistré")
            self._items[name] = cls
            return cls
        return decorator

    def get(self, name):
        try:
            return self._items[name]
        except KeyError:
            raise self.error(
                f"{self.kind} '{name}' inconnu. Disponibles : {self.names()}"
            )

    def names(self):
        return sorted(self._items)


CONNECTORS = Registry("connecteur", ConnectorNotFound)
EXTRACTORS = Registry("extracteur", ExtractionError)


# Raccourcis utilisés partout dans le code
def register_connector(name):
    return CONNECTORS.register(name)


def get_connector_class(name):
    return CONNECTORS.get(name)


def register_extractor(doc_type):
    return EXTRACTORS.register(doc_type)


def get_extractor_class(doc_type):
    return EXTRACTORS.get(doc_type)
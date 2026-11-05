
class DocumentError(Exception):
    """ Classe parent des exceptions levées lors des opérations sur les CorpusDocuments"""
    pass

class UnknownDocumentError(DocumentError):
    """Exception levée lorsque la suppression d'un document échoue parce qu'il est introuvable."""
    pass

class ProtectedDocumentError(DocumentError):
    """Exception levée lorsque la suppression d'un document échoue parce qu'il est protégé."""
    pass

class DeleteChunksError(DocumentError):
    """Exception levée lorsque la suppression des chunks de la bd vectorielle échoue."""
    pass
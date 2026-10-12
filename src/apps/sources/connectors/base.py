import uuid


class BaseConnector:
    
    def __init__(self):
        self.name = "null"
        self.list_connectors = ["null"]
        
    @property
    def n_connectors(self):
        return len(self.list_connectors)
    
    def fetch(self) -> None:
        pass
    
    def script(self, docIdList: list[uuid.UUID]) -> None:
        pass
    
    def ingest(self, docIdList: list[uuid.UUID]) -> None:
        pass
        
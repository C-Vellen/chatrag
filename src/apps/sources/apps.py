from django.apps import AppConfig


class SourcesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'sources'
    
    def ready(self):
        from sources.connectors import load_all as load_connectors
        # from sources.extractors import load_all as load_extractors
        load_connectors()
        # load_extractors()

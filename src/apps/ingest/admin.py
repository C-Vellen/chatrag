from django.contrib import admin
from .models import Collection, Source, CorpusDocument
    
@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ["id", "collection_id", "collection_name", "embedding_model", "chunk_size", "chunk_overlap", "chunk_number", "is_active"]
    
    readonly_fields = ("id", "collection_id",)
  
    
@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "client", "connector_type", "base_url", "credentials_ref", "is_active", "last_sync_at"]
    
    readonly_fields = ("id",)
          
 
@admin.register(CorpusDocument)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ["id", "external_id", "source", "collection", "title", "is_active", "status", "ingested_at", "created_at", "source_origin", "source_file", "nb_chunks", "nb_words", "nb_chars"]
    
    readonly_fields = ("id", "external_id", "collection", "nb_chunks", "nb_words", "nb_chars")
    
    

from django.contrib import admin
from .models import Collection, Source, CorpusDocument
    
@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ["id", "collection_id", "collection_name", "embedding_model", "chunk_size", "chunk_overlap", "chunk_number", "is_active"]
    
    readonly_fields = ("id", "collection_id",)
  
    
@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "client", "connector_type", "is_active", "last_sync_at"]
    
    readonly_fields = ("id","created_at")
    
    fieldsets = (
        ("Informations générales", {
            "fields": [
                ("id", "name", "created_at"),
                ("client", "connector_type", "base_url"),
            ]
        }),
        ("Configuration", {
            "fields": ["credentials_ref", "config", "is_active"],
            # "classes": ("collapse",),
        }),
        ("Informations de synchronisation", {
            "fields": ["last_sync_at", "last_sync_status", "last_sync_error"],
            "classes": ("collapse",),
        }),
    )

    
          
 
@admin.register(CorpusDocument)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ["short_id", "truncated_title", "doc_type", "remote_state", "script_status", "chunks_status", "nb_chunks", "created_at",]
    
    readonly_fields = ("id", "external_id", "collection", "created_at")
    
    fieldsets = (
            ("Informations générales", {
                "fields": [
                    ("title", "id","created_at"),
                    ("source", "doc_type", "chunks_status", "nb_chunks", "remote_state"),
                ]
            }),
            ("Origine et source", {
                "fields": [
                    ("source_url", "source_file",),
                    ("remote_hash","remote_updated_at"),
                    ],
                "classes": ("collapse",),
            }),
            ("Description", {
                "fields": [
                    ("external_id", "category", "current_hash"), 
                    ("access_level", "is_active",),
                    ("metadata",),
                    ],
                "classes": ("collapse",),
                        }),
            ("Statut script", {
                "fields": [
                    ("script_status", "script_edited", "script_hash",), 
                    ("script_raw", "script",),
                ],
                "classes": ("collapse",),
            }),
            ("Statut ingestion", {
                "fields": [
                    ("content_hash", "ingested_at", "last_error",), 
                    ("collection", ),
                ],
                "classes": ("collapse",),
            }),
        )
    def short_id(self, obj):
        return str(obj.id)[:4]

    def truncated_title(self, obj):
        title = str(obj.title)
        return f"{title[:20]}..." if len(title) > 20 else title

    short_id.short_description = "ID"
    truncated_title.short_description = "Titre"
    
    

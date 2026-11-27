import uuid
from urllib.parse import urlparse
from django.db import models
from django.db.models import Count, F
from django.db.models.signals import post_delete, pre_save, post_save
from django.urls import reverse
from django.dispatch import receiver
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from src.media_file_cleaning import auto_delete_file_on_delete, auto_delete_file_on_change
from ingest import doctypes

# Séparateur entre segments dans `CorpusDocument.script_text`. Le chunking calcule ses
# positions (char_start, char_end) sur ce texte : ne pas le changer sans réindexer.
SCRIPT_SEPARATOR = "\n\n"


# non utilisé
def valider_uri(val):
    """ Validation d'une URI (chemin vers un fichier ou url) """
    try:
        resultat = urlparse(val)
        # Une URI valide doit au moins avoir un schéma (ex: urn, file, http) 
        # ou un chemin (path)
        if not resultat.scheme and not resultat.path:
            raise ValidationError("Ceci n'est pas une URI valide.")
    except Exception:
        raise ValidationError("Format d'URI invalide.")


class Collection(models.Model):
    """ 
    collection parameters
    warning: any change in these parameters need to re-run embedding of all documents
    or to run embeddings with a new collection_name
    """
    METRICS = {
        "COSINE": "Distance Cosinus",
        "EUCLIDEAN": "Distance Euclidienne L2",
        "DOT_PRODUCT": "Produit scalaire",
    }   
    
    collection_name = models.CharField(max_length=100, default="documents", help_text="exemple: documents_chunk1000_bge-m3")
    collection_id   = models.CharField(max_length=50, blank=False)
    is_active       = models.BooleanField(default=True)
    embedding_model = models.CharField(max_length=100, default="BAAI/bge-m3", help_text="relancer l'embedding si modification")
    
    # chunk config
    chunk_size      = models.IntegerField(default=1000, help_text="taille maxi des chunks (en caractères), relancer l'embedding si modification")
    chunk_overlap   = models.IntegerField(default=200, help_text="max chunk overlap (en caractères), relancer l'embedding si modification")
    chunk_number    = models.IntegerField(default=32, help_text="nombre maxi de chunks par batch, à réduire si cpu-only")
    
    # metrics
    metrics          = models.CharField(
        max_length=20, 
        choices=METRICS, 
        default="COSINE",
        help_text="distance entre vecteurs, relancer l'embedding si modification",
        )
  
    class Meta:
        verbose_name = "Collection"

    def __str__(self):
        return f"Collection[{self.collection_name} / {self.embedding_model}]"

    @classmethod
    def get_active(cls) -> "Collection":
        """Retourne la configuration RAG active en cache infini, la config par défaut sinon"""
        config = cache.get("rag_config_active")
        if config is None:
            config = cls.objects.filter(is_active=True).first() or cls()
            cache.set("rag_config_active", config, timeout=None)
        return config

    def save(self, *args, **kwargs):
        """Invalide le cache à chaque sauvegarde via l'admin."""
        cache.delete("rag_config_active")
        super().save(*args, **kwargs)

class Source(models.Model): 
    name = models.CharField(max_length=100) 
    client = models.CharField(max_length=50) 
    connector_type = models.CharField(max_length=50) # clé du registre 
    base_url = models.URLField(blank=True, null=True) 
    credentials_ref = models.CharField(max_length=100, blank=True, null=True) # nom de variable d'env 
    config = models.JSONField(default=dict, blank=True, null=True) # mapping, options 
    is_active = models.BooleanField(default=True) 
    
    last_sync_at = models.DateTimeField(blank=True, null=True)
    last_sync_status = models.CharField(max_length=10, blank=True)  # "OK" / "ERROR"
    last_sync_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["client", "name"],
                                    name="uniq_source_client_name"),
        ]

    def __str__(self):
        return f"{self.client} – {self.name}"

# ----------------------------------------------------------------------
# CorpusDocument
# ----------------------------------------------------------------------
def document_upload_path(instance, filename):
    """
    Chemin du fichier d'origine : documents/<client>/<id du document>/<fichier>.
    L'id est un UUID généré à l'instanciation : il existe avant l'insertion en base,
    le fichier peut donc être enregistré à la création du CorpusDocument.
    """
    return f"documents/{instance.source.client}/{instance.pk}/{filename}"


class CorpusDocumentQuerySet(models.QuerySet):
    def ingested(self):
        return self.filter(corpus_status=CorpusDocument.ChunksStatus.READY)

    def to_reindex(self):
        """Ingérés dont le script a changé depuis la dernière ingestion."""
        return self.ingested().exclude(content_hash=F("script_hash"))


class CorpusDocument(models.Model):
    """Base documentaire de référence"""
 
    class AccessLevel(models.TextChoices):
        PUBLIC =        "public", _("Public")
        SUBSCRIBERS =   "subscribers", _("Abonnés")
        ADMIN =         "admin", _("Administrateurs")

    class RemoteState(models.TextChoices):            # état par rapport à la source
        UP_TO_DATE =    "OK",  _("À jour")
        MODIFIED =      "MOD", _("Modifié à la source")
        REMOVED =       "DEL", _("Introuvable à la source")
        
        @classmethod
        def colors(cls):
            """code couleur des fichiers dans le dashboard"""
            return {
                cls.UP_TO_DATE:    "text-green-600",
                cls.MODIFIED:      "text-orange-500",
                cls.REMOVED:       "text-red-600",
            }

    class ScriptStatus(models.TextChoices):           # état du script (texte / transcription)
        NONE =          "NONE",  _("Pas de script")
        IN_PROGRESS =   "WIP",   _("Script en cours")
        READY =         "READY", _("Script prêt")
        ERROR =         "ERR",   _("Erreur de script")
        
        @classmethod   
        def icons(cls):
            """icone selon le status du script"""
            return {
                cls.NONE:           "docviewer/icons/script_none.svg",
                cls.READY:          "docviewer/icons/script_ready.svg",
                cls.ERROR:          "docviewer/icons/script_error.svg",
                cls.IN_PROGRESS:    "docviewer/icons/script_spinner.svg",
            }
    class ChunksStatus(models.TextChoices):
        NONE =          'NONE',  _('Pas de chunk')
        IN_PROGRESS =   'WIP',   _("En cours d'ingestion")
        READY =         'READY', _('Documents ingérés')
        ERROR =         'ERR',   _('Documents introuvables')
        
        @classmethod
        def colors(cls):
            """code couleur des fichiers dans le dashboard"""
            return {
                cls.NONE:         "text-slate-700 bg-slate-100",
                cls.READY:    "text-slate-700 bg-emerald-50",
                cls.ERROR:       "text-rose-700 bg-rose-50",
                cls.IN_PROGRESS: "text-amber-700 bg-amber-50",
            }
     
    # --- Identité -------------------------------------------------------    
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source      = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="documents")
    collection  = models.ForeignKey("Collection", on_delete=models.CASCADE, related_name="documents")
    external_id = models.CharField(max_length=255)    # identifiant chez la source (texte)
    
    # --- Description ----------------------------------------------------    
    title       = models.CharField(max_length=500) 
    doc_type    = models.CharField(max_length=10, choices=doctypes.choices)      
    category    = models.CharField(max_length=100, blank=True, db_index=True)
    metadata    = models.JSONField(default=dict, blank=True)
    access_level= models.CharField(max_length=15, choices=AccessLevel.choices, default=AccessLevel.ADMIN)
    
    # --- Origine -------------------------------------------------------- 
    source_url  = models.URLField(max_length=500, blank=True)
    source_file = models.FileField(upload_to=document_upload_path, max_length=255,blank=True, null=True)       # fichier d'origine

    # --- État par rapport à la source ----------------------------------
    remote_state = models.CharField(max_length=3, choices=RemoteState.choices, default=RemoteState.UP_TO_DATE, db_index=True)
    remote_hash  = models.CharField(max_length=64, blank=True)   # hash du dernier contenu distant vu. A comparer à current_hash
    remote_updated_at = models.DateTimeField(null=True, blank=True) 

    # --- Script ---------------------------------------------------------
    script_status = models.CharField(max_length=5, choices=ScriptStatus.choices, default=ScriptStatus.NONE, db_index=True)
    script_raw    = models.JSONField(null=True, blank=True)   # segments bruts, jamais modifiés
    script        = models.JSONField(null=True, blank=True)       # segments utilisés (éventuellement corrigés)
    script_edited = models.BooleanField(default=False)     # corrigé à la main
    current_hash  = models.CharField(max_length=64, blank=True) # remote_hash du doc au moment du scriptage 
    script_hash   = models.CharField(max_length=64, blank=True) # hash du script (à comparer avec content_hash)
    
    # --- Ingestion ------------------------------------------------------
    chunks_status = models.CharField(max_length=5, choices=ChunksStatus.choices, default=ChunksStatus.NONE, db_index=True)
    content_hash  = models.CharField(max_length=64, blank=True)  # script_hash au moment de l'ingestion
    ingested_at   = models.DateTimeField(null=True, blank=True)
    last_error    = models.TextField(blank=True)
    nb_chunks     = models.IntegerField(blank=True, null=True)
       
    created_at  = models.DateTimeField(auto_now_add=True)
    is_active   = models.BooleanField(default=True) 
    
    objects = CorpusDocumentQuerySet.as_manager()
        
    # --- A SUPPRIMER ------------------------------------------------------
    source_origin = models.CharField(max_length=1000)   # à supprimer remplacé par source_url / uri d'origin entré par l'utilisateur, ou "download"
    video_id    = models.CharField(max_length=500, blank=True, null=True) # inclus dans external_id
    timestamp   = models.JSONField(default=dict, blank=True, null=True) # inclus dans script_raw
    duration    = models.IntegerField(blank=True, null=True) # durée totale d'une video youtube   -> inclus dans metadata
    
    
    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"],
                                    name="uniq_source_external_id"),
        ]
        indexes = [
            models.Index(fields=["source", "chunks_status"]),
        ]    
   
    def __str__(self):
        return f"{self.title[:20]} | {self.doc_type}"
    
    # ------------------------------------------------------------------
    # Type de document : tout passe par ingest/doctypes.py
    # ------------------------------------------------------------------
    def clean(self):
        super().clean()
        if self.doc_type and not doctypes.is_known(self.doc_type):
            raise ValidationError({"doc_type": f"Type de document inconnu : {self.doc_type}"})
        if self.doc_type and not self.kind.has_file and not self.source_url:
            raise ValidationError({"source_url": "URL d'origine obligatoire pour ce type de document."})

    @property
    def kind(self):
        """Spécification du type (capacités, lecteur) : DocTypeSpec(key='yt', has_timestamps=True, ...)"""
        return doctypes.get(self.doc_type)

    @property
    def get_doctype_icon(self):
        """Icone du type de fichier (boouton cliquable)"""
        return self.kind.icon
    
    @property
    def script_text(self) -> str:
        """
        Texte unique du script (segments joints par SCRIPT_SEPARATOR). Base commune du
        chunking (positions char_start / char_end) et du lecteur de texte.
        """
        return SCRIPT_SEPARATOR.join(seg["text"] for seg in (self.script or []))

    @property
    def file_url(self) -> str:
        """
        URL du fichier d'origine, "" s'il n'y en a pas. Passe par une vue qui vérifie
        `access_level` (docviewer) : jamais MEDIA_URL, qui n'a pas de contrôle d'accès.
        Exige `path("docviewer/", include("docviewer.urls"))` dans les URL du projet.
        """
        if self.source_file:
            return reverse("docviewer:file", args=[self.pk]) if self.source_file else ""
        else:
            return self.source_url 

    @property
    def text_url(self) -> str:
        """URL du texte du script (voir `script_text`), "" tant qu'il n'y a pas de script."""
        return reverse("docviewer:text", args=[self.pk]) if self.script else ""
    
    @property
    def thumbnail_url(self) -> str:
        return self.kind.thumbnail_url(self)

    def viewer_data(self, position=None) -> dict:
        """Données du lecteur ; {'viewer':'youtube', 'title': 'xxx', 'url':https://xxx, ...}
        `position` = métadonnées d'un chunk ({"start":..} ou {"page":..})."""
        return self.kind.viewer_data(self, position)

    def open_url(self, position=None) -> str:
        """Lien d'ouverture du document à la position d'un chunk."""
        return self.kind.open_url(self, position)
    
    # ------------------------------------------------------------------
    # Utilitaires : formats, couleurs pour le css, icones,...
    # ------------------------------------------------------------------
    @property
    def datef(self):
        """Retourne la date sous forme de chaîne au format jj/mm/aaaa."""
        if self.date:
            return self.date.strftime("%d/%m/%Y")
        return ""
    
    @property
    def remote_state_color(self):
        """Retourne les classes de couleur selon le remote_state """      
        return self.RemoteState.colors().get(self.remote_state, "text-slate-700")
    
    @property
    def chunks_status_color(self):
        """Retourne les classes de couleur selon le chunks_status """      
        return self.ChunksStatus.colors().get(self.chunks_status, "text-slate-700 bg-slate-100")
    
    @property
    def script_obso(self):
        """Retourne l'état d'obsolescence d'un script"""
        return (self.script_status == self.ScriptStatus.READY) and (self.current_hash != self.remote_hash)
        
    @property
    def chunks_obso(self):
        """Retourne l'état d'obsolescence des chunks"""
        if not self.content_hash:
            return False        
        return self.chunks_status == self.ChunksStatus.READY and (self.script_obso or (self.script_hash != self.content_hash))

    @property
    def get_script_icon(self):
        """Retourne les icones selon le statut du script """   
        if self.script_obso:
            return "docviewer/icons/script_obso.svg"
        return self.ScriptStatus.icons().get(self.script_status, "")
            
    @classmethod
    def docs_stat(cls):
        """Retourne le nombre de documents par chunks_status """
        counts = cls.objects.values_list('chunks_status').annotate(total=Count('id'))
        counts_dict = dict(counts)       
        color_map = cls.ChunksStatus.colors()
        return [
            {
                'status':   status.value,
                'label':    status.label,
                'count':    counts_dict.get(status.value, 0),
                'color':    color_map.get(status.value, "text-gray-800")
            }
            for status in cls.ChunksStatus
        ]    
    
    def get_file(self):
        """ liste des fichiers media, pour gérer leur mise à jour et suppression """
        return [self.source_file]
    

# Suppression des fichiers MEDIAROOT inutiles lors de la mise à jour ou suppression
@receiver(post_delete, sender=CorpusDocument)
def auto_delete_document_on_delete(sender, instance, **kwargs):
    auto_delete_file_on_delete(sender, instance) 

@receiver(pre_save, sender=CorpusDocument)
def auto_delete_document_on_change(sender, instance, **kwargs):
    auto_delete_file_on_change(sender, instance) 

# Libère le cache pour forcer la mise à jour de la configuration rag (collection)
@receiver([post_save, post_delete], sender=Collection)
def clear_config_cache(sender, instance, **kwargs):
    cache.delete("rag_config_active") 

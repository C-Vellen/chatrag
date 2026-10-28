# Proposition de Claude pour DocumentRef et Source :


# ingestion/models.py
from django.db import models
from django.utils.translation import gettext_lazy as _


class Source(models.Model):
    name = models.CharField(max_length=100)
    client = models.CharField(max_length=50, db_index=True)
    connector_type = models.CharField(max_length=50)   # clé du registre
    base_url = models.URLField(blank=True)
    credentials_ref = models.CharField(max_length=100, blank=True)
    config = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)


class DocumentQuerySet(models.QuerySet):
    def ingested(self):
        return self.filter(status=Document.Status.INGESTED)


class Document(models.Model):
    class Status(models.TextChoices):
        NEW = "NEW", _("Non ingéré")
        IN_PROGRESS = "WIP", _("En cours d'ingestion")
        INGESTED = "REG", _("Ingéré")
        ERROR = "ERR", _("Erreur d'ingestion")

    class RemoteState(models.TextChoices):
        UP_TO_DATE = "OK", _("À jour")
        MODIFIED = "MOD", _("Modifié à la source")
        REMOVED = "DEL", _("Introuvable à la source")

    source = models.ForeignKey(Source, on_delete=models.PROTECT,
                               related_name="documents")
    external_id = models.CharField(max_length=255)
    title = models.CharField(max_length=500)
    doc_type = models.CharField(max_length=30)
    category = models.CharField(max_length=100, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=3, choices=Status.choices,
                              default=Status.NEW, db_index=True)
    remote_state = models.CharField(max_length=3, choices=RemoteState.choices,
                                    default=RemoteState.UP_TO_DATE, db_index=True)

    remote_hash = models.CharField(max_length=64, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    remote_updated_at = models.DateTimeField(null=True, blank=True)
    ingested_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    objects = DocumentQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"],
                                    name="uniq_source_external_id"),
        ]
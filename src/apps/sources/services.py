from ingest.models import DocumentRef, Source, Collection



def upsert_documents(source, remote_docs): #-> SyncReport:
    # report = SyncReport()
    for rd in remote_docs:
        doc, created = DocumentRef.objects.get_or_create(
            source=source,
            external_id=rd.external_id,
            defaults={"title": rd.title, "doc_type": rd.doc_type,
                      "category": rd.category, "source_url": rd.source_url,
                      "metadata": rd.metadata, "remote_hash": rd.remote_hash,
                      "remote_updated_at": rd.remote_updated_at},
        )
        if created:
            # report.created += 1
            pass
        elif doc.remote_hash != rd.remote_hash:
            doc.remote_hash = rd.remote_hash
            doc.remote_state = DocumentRef.RemoteState.MODIFIED
            doc.save(update_fields=["remote_hash", "remote_state"])
            # report.updated += 1
        else:
            # report.unchanged += 1
    # return report
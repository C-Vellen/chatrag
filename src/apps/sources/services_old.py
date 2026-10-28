from ingest.models import DocumentRef, Source, Collection



def load_document(source:Source, remote_doc:dict) -> None:
    
    # connector = 
    
    if file:
        print("> nom fichier: ", file.name)
        source_origin = "download"
        try:
            titre = add_file(source_origin, file)
            messages.success(request, f"Nouveau document {titre} ajouté dans la liste")
        except ValueError as e:
            print(f"Erreur: {e}")
            messages.warning(request, f"Erreur: {e}")
        except Exception as e:
            messages.error(request, f"Une erreur imprévue est survenue : {e}")
    if uri:           
        print("> URI : ", uri)
        try:
            success_msg = add_uri(uri)
            messages.success(request, success_msg)
        except ValueError as e:
            messages.warning(request, f"Erreur: {e}")
        except Exception as e:
            print(f"Erreur: {e}")
            messages.error(request, f"Erreur: {e}")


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
            pass
    # return report
    
    
    
    
    
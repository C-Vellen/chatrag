import json
from django.http import JsonResponse, HttpRequest, HttpResponse, HttpResponseRedirect, HttpResponseBadRequest
from celery.result import AsyncResult
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Sum
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_GET, require_POST
from apps.special_bridge import has_special, add_documents_from_api

from src.config import settings

from ingest.models import Collection, CorpusDocument, Source
from ingest.services.ingest import add_file, add_uri, ingest #, ingest_file, ingest_uri
from ingest.inspector import delete_document, list_chunks, get_ragdb_size
from ingest.tasks import ingest_documents_task
from docviewer.access import administrator_required

from sources.exceptions import SourceError

from ingest_admin import services
from ingest_admin.forms import DocumentForm

# ---------------------------------------------------------------------------
# FONCTIONS GESTIONNAIRES DES DOCUMENTS
# ---------------------------------------------------------------------------

def add_docs(request:HttpRequest) -> None:
    """extraction des informations d'ajout manuel d'un document ou d'un dossier contenant  des documents"""
    form = DocumentForm(request.POST, request.FILES)
    print("-------------")
    if form.is_valid():
        uri = form.cleaned_data.get('uri').strip()
        file = form.cleaned_data.get('file')
        update = "with_update" in request.POST
        with_script =  "with_script" in request.POST
        print(" >>> with_script: ", with_script, "update: ", update)
        try:
            doc = services.add_manual_document(
                uri=uri,
                file=file,
                update=update,
                with_script=with_script
            )
        except ValidationError as exc:             # saisie refusée par le connecteur
            messages.error(request, " ".join(exc.messages))
        except SourceError as exc:                  # source absente ou inactive
            messages.error(request, str(exc))
        else:
            messages.success(request, f"« Document {doc.title} ajouté (non ingéré).")
    
def del_scripts(request:HttpRequest) -> None:
    """supprime les scripts des documents sélectionnés"""
    doc_ids = request.POST.getlist("doc_id")
    print(">>>>>>> ", doc_ids)
    docs = CorpusDocument.objects.filter(id__in=doc_ids)
    print(">>>>>>> ", docs)
    for doc in docs:
        doc.script_status = doc.ScriptStatus.NONE
        doc.script_hash = ""
        doc.script_raw = ""
        doc.script = "!!!!!!!!!!!!!"
        doc.save()
        
        

    

#=============================================
# Fonctions à passer en tâches celery
def sync_docs(request:HttpRequest) ->None:
    """extraction des informations pour synchroniser les documents avec une base documentaire externe"""
    source_id = request.POST.get('doc_id')
    services.sync_from_source(source_id)

# def script_docs(request:HttpRequest) -> None:
#     """extraction de la liste des ids des documents à scripter"""
#     doc_ids = request.POST.getlist("doc_id")    
#     services.add_script(doc_ids)

def ingest_docs(request:HttpRequest) -> None:
    """extraction de la liste des ids des documents à scripter"""
    doc_ids = request.POST.getlist("doc_id")
    print(">>>>>>> ", doc_ids)
    services.ingest_documents(doc_ids)
#=============================================


# --- Messages de succès/erreur pour la purge ou suppression des documents
def _deleted_chunks_success_message(result:list[tuple]) -> str:
    """Construit le message de succès de la purge de chunks"""
    message = []
    for title, nb in result:
        msg = f"Document \"{title[:20]}...\""
        msg += f" -> {nb} chunks nettoyés." if nb != 0 else " -> aucun chunk trouvé."
        message.append(msg)
    return mark_safe("<br>".join(message))

def _deleted_chunks_unkonwn_message(result:list[tuple]) -> str:
    """Construit le message de la purge de chunks si document introuvable"""
    message = []
    for doc_id, nb in result:
        msg = f"Document [id: {str(doc_id)}] est introuvable"
        msg += f" -> {nb} chunks nettoyés." if nb != 0 else " -> aucun chunk trouvé."
        message.append(msg)
    return mark_safe("<br>".join(message))

def _deleted_documents_success_message(result:list[tuple]) -> str:
    """Construit le message de succès de la suppression de documents"""
    message = []
    for title, nb in result:
        msg = f"Document \"{title[:20]}...\" supprimé"
        msg += f" -> {nb} chunks nettoyés." if nb != 0 else " -> aucun chunk trouvé."
        message.append(msg)
    return mark_safe("<br>".join(message))

def _deleted_documents_unkonwn_message(result:list[tuple]) -> str:
    """Construit le message de la suppression de documents si document introuvable"""
    message = []
    for err, nb in result:
        msg = err 
        msg += f" -> {nb} chunks nettoyés." if nb != 0 else " -> aucun chunk trouvé."
        message.append(msg)
    return mark_safe("<br>".join(message))

def _deleted_documents_protected_message(result:list[tuple]) -> str:
    """Construit le message de suppression de documents si document protégé"""
    message = []
    for err, nb in result:
        msg = err + " -> document et chunks non supprimés."
        message.append(msg)
    return mark_safe("<br>".join(message))


@administrator_required
@require_POST
def delete_scripts(request) ->JsonResponse:
    """supprime les scripts des documents sélectionnés"""
    doc_ids = request.POST.getlist("doc_id")
    docs = CorpusDocument.objects.filter(id__in=doc_ids)
    for doc in docs:
        doc.script_status = doc.ScriptStatus.NONE
        doc.script_hash = ""
        doc.script_raw = ""
        doc.script = ""
        doc.save()
    messages.success(request, f"{len(doc_ids)} scripts de documents ont été supprimé.")
    return JsonResponse({"status": "ok"})  

@administrator_required
@require_POST
def purge_documents(request:HttpRequest) ->JsonResponse:
    """supprime les embeddings de ragdb pour les documents sélectionnés"""
    doc_ids = request.POST.getlist("doc_id")
    result = services.purge_documents(doc_ids)
    total_deleted_chunks = sum([elt[1] for elt in result["success"] + result["unknown"]]) 
    messages.success(request, f"{total_deleted_chunks} chunks ont été supprimés avec succès de la bd vectorielle.")
    messages.success(request, _deleted_chunks_success_message(result["success"]))
    messages.error(request, _deleted_chunks_unkonwn_message(result["unknown"]))
    return JsonResponse({"status": "ok"})  
    
        
@administrator_required
@require_POST
def delete_documents(request:HttpRequest) ->JsonResponse:
    """supprime les embeddings de ragdb et les documents sélectionnés"""
    doc_ids = request.POST.getlist("doc_id")
    result = services.delete_documents(doc_ids)  
    messages.success(request, f"{len(result["success"])} documents ont été supprimés avec succès.")
    messages.success(request, _deleted_documents_success_message(result["success"]))
    messages.error(request, _deleted_documents_unkonwn_message(result["unknown"]))
    messages.error(request, _deleted_documents_protected_message(result["protected"]))
    return JsonResponse({"status": "ok"})  
                 
    
    
# ---------------------------------------------------------------------------    
# DICTIONNAIRE DE DISPATCH DES ACTIONS
# ---------------------------------------------------------------------------
ACTIONS = {
    "add-docs":     add_docs,
    "sync-docs":    sync_docs,
    # "script-docs":  script_docs,
    "ingest-docs":  ingest_docs,
    "del-scripts": del_scripts,
    # "remove" et "purge" sont traités via javascript et popup de confirmation
}


# ---------------------------------------------------------------------------    
# FONCTION DE DISPATCH DES ACTIONS
# ---------------------------------------------------------------------------
def documents_action(request:HttpRequest) ->HttpResponseRedirect|HttpResponseBadRequest:
    """
    Gestion de la liste des documents de référence:
    - ajout manuel deouis le formulaire
    - synchronisation avec une base documentaire
    - script des documents
    - ingestion des documents (-> embeddings)
    - purge d'un document (-> suppression emmbeddings)
    - suppression d'un document
    - modification du degré de priorité d'un document
    - activation / désactivation document
    """
    action_key = request.POST.get("action")
    
    handler = ACTIONS.get(action_key)
    if handler is None:
        return HttpResponseBadRequest()
    print(handler)
    handler(request)
    return redirect("ingest_admin:dashboard")


# ---------------------------------------------------------------------------    
# VUE PRINCIPALE : DASHBOARD DES DOCUMENTS
# ---------------------------------------------------------------------------
def dashboard(request:HttpRequest) -> HttpResponse:
    """ 
    Tableau de bord des documents:
    - liste des documents
    - consultation des documents, des scripts, des chunks
    - actions d'ajout, synchronisation, script, ingestion, suppression
    """
    collection = Collection.get_active()
    task_id = None
    if request.method == "POST":
        documents_action(request)
        
    docs = CorpusDocument.objects.filter(collection=collection, is_active=True).order_by("-created_at")       
    sources = Source.objects.filter(is_active=True)
    form = DocumentForm()
    
    context = {
        "title": "Liste des documents ingérés:",     
        "collection":collection,
        "sources":sources,
        "docs":docs,
        "docs_stat": CorpusDocument.docs_stat(),
        "n_chunks": CorpusDocument.objects.aggregate(total=Sum('nb_chunks'))["total"],
        "form":form,
        "db_size": get_ragdb_size(),
        "task_id":           task_id,
        # "ingestion_running": ingestion_running,
        "has_special": has_special,
    }
    
    return render(request, "ingest_admin/dashboard.html", context)
   




   
# def read_chunks(request, document_id: str): 
#     """Renvoie un html de tous les chunks du document sélectionné + surbrillance du chunk sélectionné"""
    
#     try:
#         chunk_index = int(request.GET.get("chunk", None))
#     except ValueError:
#         chunk_index = None
        
#     doc = get_object_or_404(CorpusDocument, id=document_id)
#     chunks = list_chunks(str(document_id))
    
#     context = {
#         "doc":          doc,
#         "chunks":       [c["content"] for c in chunks],
#         "chunk_index":  chunk_index
#     } 

#     return render(request, "docviewer/chunks_viewer.html", context)
  
  
  
   

# A supprimer
def documents_list(request:HttpRequest):
    """ Liste des documents ingérés + interface pour ingérer un nouveau document"""
    
    collection = Collection.get_active()
    form = DocumentForm()
    task_id = None
        
    if request.method == "POST":
        print("------- POST -----------")
        print("="*50)
        print(request.POST)
        print("="*50)
        if 'manual-import' in request.POST:
            # print("......add......")
            
            form = DocumentForm(request.POST, request.FILES)
            if form.is_valid():
                file = form.cleaned_data.get('file')
                uri = form.cleaned_data.get('uri')
                source = Source.objects.get(connector_type="manual")
                load_document(source, 
                              {'file': file,
                               'uri': uri})
                
                
                # if file:
                #     print("> nom fichier: ", file.name)
                #     source_origin = "download"
                #     try:
                #         titre = add_file(source_origin, file)
                #         messages.success(request, f"Nouveau document {titre} ajouté dans la liste")
                #     except ValueError as e:
                #         print(f"Erreur: {e}")
                #         messages.warning(request, f"Erreur: {e}")
                #     except Exception as e:
                #         messages.error(request, f"Une erreur imprévue est survenue : {e}")
                # if uri:           
                #     print("> URI : ", uri)
                #     try:
                #         success_msg = add_uri(uri)
                #         messages.success(request, success_msg)
                #     except ValueError as e:
                #         messages.warning(request, f"Erreur: {e}")
                #     except Exception as e:
                #         print(f"Erreur: {e}")
                #         messages.error(request, f"Erreur: {e}")
                return redirect("ingest_admin:documents_list")
            
            
        elif 'script-documents' in request.POST:
                print("......ingest......")
                form = DocumentForm(request.POST)
                if form.is_valid():
                    docIdList = request.POST.getlist("doc")
                    docs = CorpusDocument.objects.filter(id__in=request.POST.getlist("doc"))
                    for doc in docs:                    
                        ingest(doc)  
                    
                    
                    
        elif 'ingest-documents' in request.POST:
            print("......ingest......")
            form = DocumentForm(request.POST)
            if form.is_valid():
                #----
                docIdList = request.POST.getlist("doc")
                # NOUVELLE VERSION : AVEC task CELERY
                # if docIdList:
                #     print(docIdList)
                #     # .delay() envoie la tâche dans Redis et retourne IMMÉDIATEMENT
                #     # un AsyncResult avec un task_id unique.
                #     # Django n'attend PAS la fin de l'ingestion.
                #     task = ingest_documents_task.delay(docIdList)
                #     task_id = task.id

                #     # Stocke le task_id en session pour le retrouver si l'utilisateur
                #     # navigue et revient sur la page
                #     request.session['ingest_task_id'] = task_id
                
                # ANCIENNE VERSION : APPEL DIRECT A INGESTION
                docs = CorpusDocument.objects.filter(id__in=request.POST.getlist("doc"))
                for doc in docs:                    
                    ingest(doc)                   
                #----
                
            elif 'delete-documents' in request.POST:
                print("......delete......")
                form = DocumentForm(request.POST)
                if form.is_valid(): 
                    docIdList = request.POST.getlist("doc")
                        
    
    # Récupère le task_id en session (si ingestion en cours)
    task_id = task_id or request.session.get('ingest_task_id')

    # Détermine si une ingestion est en cours
    ingestion_running = False
    if task_id:
        result = AsyncResult(task_id)
        # PENDING = en attente, PROGRESS = en cours
        ingestion_running = result.state in ('PENDING', 'PROGRESS')
        if result.state == 'SUCCESS':
            # Ingestion terminée → on nettoie la session
            del request.session['ingest_task_id']
            task_id = None
         
                
    
    docs = CorpusDocument.objects.filter(collection=collection, is_active=True).order_by("-created_at")       
    
    ingestion_running = False
    docs_stat = CorpusDocument.docs_stat()
       
    context = {
        "title": "Liste des documents ingérés:",     
        "collection":collection,
        "docs":docs,
        "docs_stat": CorpusDocument.docs_stat(),
        "n_chunks": CorpusDocument.objects.aggregate(total=Sum('nb_chunks'))["total"],
        "form":form,
        "db_size": get_ragdb_size(),
        "task_id":           task_id,
        "ingestion_running": ingestion_running,
        "has_special": has_special,
    }
    
    
    return render(request, "ingest_admin/list.html", context)
    
           

  


def update_list(request):
    return redirect("ingest_admin:documents_list")
    

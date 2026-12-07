import json
from django.http import JsonResponse, HttpRequest, HttpResponse, HttpResponseRedirect, HttpResponseBadRequest
from celery.result import AsyncResult
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Sum
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST
from apps.special_bridge import has_special, add_documents_from_api

from src.config import settings

from ingest.models import Collection, CorpusDocument, Source
from ingest.inspector import get_ragdb_size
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
    # messages.success(request, _deleted_chunks_success_message(result["success"]))
    # messages.error(request, _deleted_chunks_unkonwn_message(result["unknown"]))
    return JsonResponse({"status": "ok"})  
    
        
@administrator_required
@require_POST
def delete_documents(request:HttpRequest) ->JsonResponse:
    """supprime les embeddings de ragdb et les documents sélectionnés"""
    doc_ids = request.POST.getlist("doc_id")
    result = services.delete_documents(doc_ids)  
    messages.success(request, f"{len(result["success"])} documents ont été supprimés avec succès.")
    # messages.success(request, _deleted_documents_success_message(result["success"]))
    # messages.error(request, _deleted_documents_unkonwn_message(result["unknown"]))
    # messages.error(request, _deleted_documents_protected_message(result["protected"]))
    return JsonResponse({"status": "ok"})  
                 
    
    
# ---------------------------------------------------------------------------    
# DICTIONNAIRE DE DISPATCH DES ACTIONS
# ---------------------------------------------------------------------------
ACTIONS = {
    "add-docs":     add_docs,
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
   
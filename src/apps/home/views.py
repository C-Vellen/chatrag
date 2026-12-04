from django.shortcuts import render, redirect


def index(request):
    context = {
            "titre_onglet": "Titre-onglet",
        }
    return redirect("ingest_admin:dashboard")
    
    # return render(request, "home/index.html", context)

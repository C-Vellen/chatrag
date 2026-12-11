from django.conf import settings
from home.models import Libelles, Style


def inject_style(request):
    # Récupère le style actif
    style = Style.get_active()
    return {'style': style}

def inject_context(request):
    # Récupère le style actif
    context = {lib.description:lib for lib in Libelles.objects.all()}
    context.update({
        "debug": settings.DEBUG,
        "user": request.user,
            })
    return context
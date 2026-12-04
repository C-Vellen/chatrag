import os
from .base import BASE_DIR, INSTALLED_APPS, MIDDLEWARE


SECRET_KEY = "django-insecure-<50-char-password>"
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
CSRF_TRUSTED_ORIGINS = ["http://127.0.0.1:8000", "http://localhost:8000"]

INSTALLED_APPS += [
    "debug_toolbar",
    "django_browser_reload",
    ]

MIDDLEWARE += [
    "debug_toolbar.middleware.DebugToolbarMiddleware",
    "django_browser_reload.middleware.BrowserReloadMiddleware",
    ] 

MEDIA_ROOT = os.path.join(BASE_DIR, "media")

# désactivation du cache en dev pour que les modifications sur les fichiers statiques soient prises en compte:
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"




LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "docker": {
            # {name} = nom complet du module (ex: mon_app.views)
            # {filename} = nom du fichier (ex: views.py)
            # {funcName} = nom de la fonction (ex: ma_vue)
            # {lineno} = numéro de ligne (très pratique pour déboguer)
            "format": "[{levelname}] {asctime} | {name} ({filename}:{funcName}:{lineno}) -> {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "docker",
        },
    },
    # "root" capture TOUS les loggers qui ne sont pas explicitement définis ci-dessous
    # (y compris toutes vos applications Django sans avoir à les lister une par une)
    "root": {
        "handlers": ["console"],
        "level": os.getenv("DJANGO_LOG_LEVEL", "INFO"),
    },
    "loggers": {
        # Garde les logs internes de Django (requêtes HTTP, erreurs) propres et lisibles
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

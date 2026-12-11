import os
import sys
import socket
# import importlib.util
from pathlib import Path
# from dotenv import load_dotenv
from src.config import env

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

APPS_DIR = os.path.join(BASE_DIR, "apps")
sys.path.insert(1, APPS_DIR)

# # load database parameters in environnement:
# dotenv_path = Path( os.path.join(BASE_DIR, '../.env'))
# load_dotenv(dotenv_path=dotenv_path)

SECRET_KEY = env.secret_key

# Application definition
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "home",
    "user",
    "ingest",
    "ingest_admin",
    "sources",
    "retrieval",
    "chat",
    "docviewer",
    "solo",
    "tailwind",
    "theme",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Middleware d'authentification utilisateur (toujours en dernier)
MIDDLEWARE.append('user.middleware.UserMiddleware')

ROOT_URLCONF = "src.urls"

TEMPLATES = [
    {
	"BACKEND": "django.template.backends.django.DjangoTemplates",
	"DIRS": [
	    os.path.join(BASE_DIR, "templates"),
	],
	"APP_DIRS": True,
	"OPTIONS": {
	    "context_processors": [
		"django.template.context_processors.debug",
		"django.template.context_processors.request",
		"django.contrib.auth.context_processors.auth",
		"django.contrib.messages.context_processors.messages",
        "home.context_processors.inject_style",
        "home.context_processors.inject_context",
	    ],
	},
    },
]

WSGI_APPLICATION = "src.wsgi.application"

DATABASES = {
    'default':{
        'ENGINE':env.db_eng,
        'NAME':env.db_name,
        'USER':env.db_user,
        'PASSWORD':env.db_password,
        'HOST':env.db_host,
        'PORT':  env.db_port,
    }
}
        
        
        
# 	'ENGINE': os.environ.get("DB_ENG", 'postgres'),
# 	'NAME': os.environ.get("DB_NAME", 'table'),
# 	'USER': os.environ.get("DB_USER", 'postgres'),
# 	'PASSWORD': os.environ.get("DB_PASSWORD", 'passwd'),
# 	'HOST': os.environ.get("DB_HOST", '127.0.0.1'),
# 	'PORT': int(os.environ.get("DB_PORT", "5432")),
#     }
# }

# Password validation
# https://docs.djangoproject.com/en/4.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
	"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
	"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
	"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
	"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization
# https://docs.djangoproject.com/en/4.2/topics/i18n/

LANGUAGE_CODE = "fr"

TIME_ZONE = "Europe/Paris"

USE_I18N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/3.2/howto/static-files/

# url d'accès des fichiers statiques:
STATIC_URL = "/static/"

# fichiers statiques source:
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, "static"),
    # os.path.join(BASE_DIR, "theme/static"),
]

# Configuration des media :
MEDIA_URL = "/media/"

# Default primary key field type
# https://docs.djangoproject.com/en/3.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# pour Django debug-toolbar
INTERNAL_IPS = ["127.0.0.1"]
# recherche et ajoute l'IP de la machine vue depuis Docker (nécessaire pour Django debug-toolbar)
hostname, _, ips = socket.gethostbyname_ex(socket.gethostname()) 
INTERNAL_IPS += [ip[: ip.rfind(".")] + ".1" for ip in ips]

# url de la page de connexion :
LOGIN_URL = "/user/nonautorise"

AUTH_USER_MODEL = "user.User"

# nom de l'app tailwindcss :
TAILWIND_APP_NAME = "theme"

# app spécifique 
def _app_is_ready(app_path) -> bool:
    """Vérifie qu'une apps est présente ET contient du vrai code."""
    sentinel = Path(f"/app/src/apps/{app_path}/apps.py" )
    return sentinel.is_file()

# Configuration Celery 

# Broker : Redis reçoit les tâches envoyées par Django et les met en file d'attente pour les workers Celery
CELERY_BROKER_URL = env.redis_url

# Backend : Redis stocke les résultats et états des tâches (permet à Django de savoir si une tâche est en cours, terminée, en erreur)
CELERY_RESULT_BACKEND = env.redis_url

# Sérialisation JSON 
CELERY_TASK_SERIALIZER   = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT    = ['json']

# Fuseau horaire cohérent avec Django
CELERY_TIMEZONE = TIME_ZONE

# Garde les résultats 24h dans Redis (évite d'encombrer la mémoire)
CELERY_RESULT_EXPIRES = 86400


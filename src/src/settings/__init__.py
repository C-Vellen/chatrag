from .base import *
from ..app_celery import app as app_celery
__all__ = ('app_celery',)

try:
    from .develop import *
except ModuleNotFoundError:
    pass

try:
    from .production import *
except ModuleNotFoundError:
    pass
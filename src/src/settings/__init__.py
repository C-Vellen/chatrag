import os
from .base import *
from ..app_celery import app as app_celery
__all__ = ('app_celery',)


env = os.getenv("ENV", "development").lower()

if env in ("prod", "production"):
    from .production import *
else:
    from .develop import *

# try:
#     from .develop import *
# except ModuleNotFoundError:
#     pass

# try:
#     from .production import *
# except ModuleNotFoundError:
#     pass
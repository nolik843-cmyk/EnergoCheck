from .base import *  # noqa: F401,F403

DEBUG = True

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    }
}

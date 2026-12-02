"""Demonstração local: selecione explicitamente --settings=config.settings_demo."""

import secrets

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403

DEMO_MODE = True
DEMO_PRIVATE_DIR = BASE_DIR / ".demo_privado"
load_dotenv(DEMO_PRIVATE_DIR / "demo.env")

# Nunca reutiliza a chave de sessão nem as chaves VAPID do desenvolvimento.
_arquivo_segredo = DEMO_PRIVATE_DIR / "secret_key"
SECRET_KEY = os.environ.get("DEMO_SECRET_KEY") or (
    _arquivo_segredo.read_text(encoding="utf-8").strip()
    if _arquivo_segredo.is_file() else secrets.token_urlsafe(64)
)
VAPID_PUBLIC_KEY = os.environ.get("DEMO_VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.environ.get("DEMO_VAPID_PRIVATE_KEY", "")
VAPID_ADMIN_EMAIL = os.environ.get("DEMO_VAPID_ADMIN_EMAIL", "")

DEMO_DATABASE_PATH = BASE_DIR / "db_demo.sqlite3"
if DEMO_DATABASE_PATH.exists() and (BASE_DIR / "db.sqlite3").exists():
    if DEMO_DATABASE_PATH.samefile(BASE_DIR / "db.sqlite3"):
        raise ImproperlyConfigured("O banco demo não pode apontar para o banco de desenvolvimento.")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DEMO_DATABASE_PATH,
    },
}
DEBUG = True  # Servidor acadêmico local, com arquivos estáticos do Django.
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
SESSION_COOKIE_NAME = "classroom_demo_session"
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
TEMPLATES = [
    {
        **template,
        "OPTIONS": {
            **template["OPTIONS"],
            "context_processors": [
                *template["OPTIONS"]["context_processors"],
                "config.context_processors.ambiente_demo",
            ],
        },
    }
    for template in TEMPLATES
]

from pathlib import Path

from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection


def validar_banco_demo():
    """Recusa bancos de desenvolvimento, inclusive aliases por link de arquivo."""
    if (
        not getattr(settings, "DEMO_MODE", False)
        or settings.SETTINGS_MODULE != "config.settings_demo"
        or connection.vendor != "sqlite"
    ):
        raise CommandError("Use exclusivamente --settings=config.settings_demo.")

    nome = str(connection.settings_dict["NAME"])
    # O runner do Django usa memória; nunca habilita outro banco em disco.
    if nome == ":memory:" or nome.startswith("file:memorydb_"):
        return
    banco = Path(nome).resolve()
    esperado = (Path(settings.BASE_DIR) / "db_demo.sqlite3").resolve()
    desenvolvimento = Path(settings.BASE_DIR) / "db.sqlite3"
    if banco != esperado or (
        desenvolvimento.exists() and banco.exists() and banco.samefile(desenvolvimento)
    ):
        raise CommandError("Operação recusada: o banco não é o db_demo.sqlite3 isolado.")

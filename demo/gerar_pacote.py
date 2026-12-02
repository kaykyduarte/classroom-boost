"""Exporta fontes e uma cópia consistente do banco demo, sem segredos ou Git."""

import argparse
import ast
import hashlib
import json
import re
import shutil
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path


def remover_chave_desenvolvimento(texto):
    linhas = texto.splitlines(keepends=True)
    for node in ast.parse(texto).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "SECRET_KEY" for t in node.targets
        ):
            linhas[node.lineno - 1:node.end_lineno] = [
                'SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")  # Configuração demo substitui esta chave.\n'
            ]
            return "".join(linhas)
    raise ValueError("Configuração base sem SECRET_KEY reconhecível; revise a exportação.")


def proteger_manage_demo(texto):
    guarda = '''
# Exportação portátil: exige demonstração explícita antes de inicializar o Django.
if __name__ == "__main__":
    _modulos_demo = [a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--settings=")]
    if "--settings" in sys.argv:
        _pos_demo = sys.argv.index("--settings") + 1
        _modulos_demo.append(sys.argv[_pos_demo] if _pos_demo < len(sys.argv) else "")
    _ok_demo = (all(m == "config.settings_demo" for m in _modulos_demo) if _modulos_demo
                else os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings_demo")
    if not _ok_demo:
        raise SystemExit("Pacote portatil: use --settings=config.settings_demo. Nenhum banco foi aberto.")
'''
    if "import sys\n" not in texto:
        raise ValueError("manage.py não reconhecido; revise a proteção do pacote.")
    return texto.replace("import sys\n", "import sys\n" + guarda, 1)


def copiar_banco_demo(origem, destino):
    origem, destino = Path(origem).resolve(), Path(destino).resolve()
    if origem.name != "db_demo.sqlite3" or not origem.is_file() or destino.exists():
        raise ValueError("Informe o banco demo existente e um destino novo.")
    desenvolvimento = origem.parent / "db.sqlite3"
    if desenvolvimento.exists() and origem.samefile(desenvolvimento):
        raise ValueError("O banco demo não pode ser um link para o desenvolvimento.")
    # A reserva de escrita impede outros escritores durante o backup SQLite.
    with closing(sqlite3.connect(origem.as_uri() + "?mode=rw", uri=True, timeout=0)) as reserva:
        try:
            reserva.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("Banco em escrita. Encerre servidor e lembretes antes de exportar.") from exc
        try:
            with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
                with closing(sqlite3.connect(destino)) as copia:
                    leitura.backup(copia)
        finally:
            reserva.rollback()
    with closing(sqlite3.connect(destino)) as copia:
        copia.execute("PRAGMA journal_mode=DELETE")
        tabelas = {r[0] for r in copia.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"usuarios_usuario", "notificacoes_pushsubscription", "django_session"}.issubset(tabelas):
            raise ValueError("O banco demo não contém o esquema esperado.")
        # Limpa somente a cópia exportada; o banco original não é alterado.
        copia.execute("DELETE FROM notificacoes_pushsubscription")
        copia.execute("DELETE FROM django_session")
        copia.commit()
        copia.execute("VACUUM")
        if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Falha na integridade da cópia SQLite.")


def gerar_pacote(raiz, destino, dependencias=()):
    raiz, destino = Path(raiz).resolve(), Path(destino).resolve()
    if destino == raiz or raiz in destino.parents:
        raise ValueError("Gere o pacote fora da raiz do repositório.")
    destino.mkdir(parents=True, exist_ok=True)
    pasta = destino / "Classroom-Boost-Apresentacao"
    pasta.mkdir()  # Recusa sobrescrever uma exportação anterior.
    projeto = pasta / "classroom-boost"
    projeto.mkdir()
    permitidas = {"config", "usuarios", "atividades", "notificacoes", "chat", "gamificacao", "templates", "static", "demo"}
    proibidas = {".git", ".venv", ".venv314", "__pycache__", ".demo_privado", "staticfiles", "dependencias"}
    sufixos = {".py", ".html", ".css", ".js", ".json", ".svg", ".png", ".ico", ".ps1", ".md"}
    candidatos = [raiz / "manage.py", raiz / "requirements.txt", raiz / "docs/DEMONSTRACAO.md"]
    for nome in sorted(permitidas):
        candidatos.extend((raiz / nome).rglob("*"))
    for caminho in candidatos:
        relativo = caminho.relative_to(raiz)
        if not caminho.is_file() or caminho.is_symlink() or any(p in proibidas for p in relativo.parts):
            continue
        permitido = (
            relativo.as_posix() in {"manage.py", "requirements.txt", "docs/DEMONSTRACAO.md"}
            or (relativo.parts[0] in permitidas and caminho.suffix.lower() in sufixos)
        )
        if not permitido or caminho.name.startswith(".env"):
            continue
        alvo = projeto / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        if relativo.as_posix() == "config/settings.py":
            alvo.write_text(remover_chave_desenvolvimento(caminho.read_text(encoding="utf-8-sig")), encoding="utf-8")
        elif relativo.as_posix() == "manage.py":
            alvo.write_text(proteger_manage_demo(caminho.read_text(encoding="utf-8-sig")), encoding="utf-8")
        elif relativo.as_posix() == "static/css/app.css":
            css = caminho.read_text(encoding="utf-8-sig")
            alvo.write_text(re.sub(r"^@import.*fonts\.googleapis\.com.*$", "", css, flags=re.MULTILINE), encoding="utf-8")
        else:
            shutil.copy2(caminho, alvo)
    copiar_banco_demo(raiz / "db_demo.sqlite3", projeto / "db_demo.sqlite3")
    for nome in ("comum.ps1", "preparar_demo.ps1", "iniciar_demo.ps1", "iniciar_lembretes.ps1", "INSTRUCOES.md"):
        shutil.copy2(raiz / "demo" / nome, pasta / nome)
    rodas = pasta / "dependencias"
    rodas.mkdir()
    for origem in dependencias:
        for roda in Path(origem).glob("*.whl"):
            alvo = rodas / roda.name
            if alvo.exists():
                if hashlib.sha256(alvo.read_bytes()).digest() != hashlib.sha256(roda.read_bytes()).digest():
                    raise ValueError("Wheels com mesmo nome e conteúdo diferente.")
            else:
                shutil.copy2(roda, alvo)
    manifesto = {
        p.relative_to(pasta).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in pasta.rglob("*") if p.is_file()
    }
    (pasta / "manifesto-sha256.json").write_text(json.dumps(manifesto, indent=2), encoding="utf-8")
    arquivo = destino / "Classroom-Boost-Apresentacao.zip"
    with zipfile.ZipFile(arquivo, "x", zipfile.ZIP_DEFLATED) as z:
        for caminho in pasta.rglob("*"):
            if caminho.is_file():
                z.write(caminho, caminho.relative_to(destino))
    with zipfile.ZipFile(arquivo) as z:
        if z.testzip() is not None:
            raise ValueError("Falha na integridade do ZIP.")
    return arquivo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, required=True)
    parser.add_argument("--dependencias", type=Path, action="append", default=[])
    args = parser.parse_args()
    try:
        arquivo = gerar_pacote(Path(__file__).resolve().parent.parent, args.destino, args.dependencias)
    except (ValueError, FileExistsError, sqlite3.Error) as erro:
        parser.error(str(erro))
    print(f"ZIP criado: {arquivo}\nTamanho: {arquivo.stat().st_size} bytes")


if __name__ == "__main__":
    main()

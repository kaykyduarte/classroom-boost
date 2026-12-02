"""Cria segredos locais de demonstração, sem exibir valores ou acessar o banco."""

import argparse
import base64
import secrets
from pathlib import Path


def preparar_segredo(diretorio):
    diretorio.mkdir(parents=True, exist_ok=True)
    caminho = diretorio / "secret_key"
    try:
        with caminho.open("x", encoding="utf-8") as arquivo:
            arquivo.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
    return caminho


def preparar_vapid(diretorio, contato):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    if not contato.startswith("mailto:") or "@" not in contato or any(c in contato for c in "\r\n\"'"):
        raise ValueError("Informe um contato mailto: válido, sem quebras de linha.")
    diretorio.mkdir(parents=True, exist_ok=True)
    chave_path = diretorio / "vapid_private.pem"
    env_path = diretorio / "demo.env"
    if chave_path.exists() or env_path.exists():
        raise FileExistsError("Configuração VAPID já existe. Nenhum arquivo foi substituído.")
    chave = ec.generate_private_key(ec.SECP256R1())
    privada = chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())
    publica = chave.public_key().public_bytes(serialization.Encoding.X962,
                                             serialization.PublicFormat.UncompressedPoint)
    with chave_path.open("xb") as arquivo:
        arquivo.write(privada)
    with env_path.open("x", encoding="utf-8") as arquivo:
        arquivo.write(
            "DEMO_VAPID_PUBLIC_KEY=" + base64.urlsafe_b64encode(publica).rstrip(b"=").decode() + "\n"
            "DEMO_VAPID_PRIVATE_KEY=.demo_privado/vapid_private.pem\n"
            "DEMO_VAPID_ADMIN_EMAIL=" + contato + "\n"
        )
    return chave_path, env_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vapid", action="store_true")
    parser.add_argument("--contato", default="")
    args = parser.parse_args()
    diretorio = Path(__file__).resolve().parent.parent / ".demo_privado"
    preparar_segredo(diretorio)
    if args.vapid:
        try:
            preparar_vapid(diretorio, args.contato)
        except (ValueError, FileExistsError) as erro:
            parser.error(str(erro))
    print("Configuração privada local preparada; valores não exibidos.")


if __name__ == "__main__":
    main()

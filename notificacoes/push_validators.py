import base64
import binascii
import re

from urllib.parse import urlsplit


HOSTS_PUSH_PERMITIDOS = {
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
}


def validar_endpoint(endpoint):
    if not isinstance(endpoint, str):
        return False

    if not endpoint or len(endpoint) > 2048:
        return False

    if any(c.isspace() for c in endpoint) or "\\" in endpoint:
        return False

    try:
        url = urlsplit(endpoint)

        return (
            url.scheme == "https"
            and url.hostname in HOSTS_PUSH_PERMITIDOS
            and url.port in (None, 443)
            and url.username is None
            and url.password is None
            and bool(url.path.strip("/"))
            and not url.fragment
        )

    except ValueError:
        return False


def validar_chave(chave, tamanho):
    if not isinstance(chave, str):
        return False

    if not chave or len(chave) > 255:
        return False

    if not re.fullmatch(r"[A-Za-z0-9_-]+", chave):
        return False

    try:
        padding = "=" * (-len(chave) % 4)

        dados = base64.b64decode(
            chave + padding,
            altchars=b"-_",
            validate=True,
        )

        if len(dados) != tamanho:
            return False

        if tamanho == 65 and dados[0] != 4:
            return False

        return True

    except (ValueError, binascii.Error):
        return False


def validar_inscricao(dados):
    if not isinstance(dados, dict):
        return False

    chaves = dados.get("keys")

    if not isinstance(chaves, dict):
        return False

    return (
        validar_endpoint(dados.get("endpoint"))
        and validar_chave(chaves.get("p256dh"), 65)
        and validar_chave(chaves.get("auth"), 16)
    )

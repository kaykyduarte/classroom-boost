import json
import logging

from pathlib import Path

import requests
from functools import partial

from django.conf import settings
from django.db import transaction
from pywebpush import webpush, WebPushException

from .models import PushSubscription
from .push_validators import validar_endpoint


logger = logging.getLogger(__name__)


class SessaoPushSegura(requests.Session):

    def request(self, method, url, **kwargs):
        kwargs["allow_redirects"] = False

        return super().request(
            method,
            url,
            **kwargs,
        )


def desativar_inscricao(inscricao):
    inscricao.ativa = False

    inscricao.save(
        update_fields=["ativa", "atualizada_em"]
    )


def enviar_push(inscricao):
    if not inscricao.ativa:
        return False

    if not validar_endpoint(inscricao.endpoint):
        logger.warning(
            "Endpoint inválido. Inscrição ID: %s",
            inscricao.pk,
        )

        return False

    if not all([
        settings.VAPID_PUBLIC_KEY,
        settings.VAPID_PRIVATE_KEY,
        settings.VAPID_ADMIN_EMAIL,
    ]):
        logger.warning("Configuração VAPID incompleta.")
        return False

    caminho_chave = (
        Path(settings.BASE_DIR)
        / settings.VAPID_PRIVATE_KEY
    )

    subscription_info = {
        "endpoint": inscricao.endpoint,
        "keys": {
            "p256dh": inscricao.p256dh,
            "auth": inscricao.auth,
        },
    }

    payload = json.dumps(
        {
            "titulo": "Classroom Boost",
            "mensagem": "Você possui uma nova notificação.",
        },
        ensure_ascii=False,
    )

    try:
        with SessaoPushSegura() as sessao:
            response = webpush(
                subscription_info=subscription_info,
                data=payload,
                vapid_private_key=str(caminho_chave),
                vapid_claims={
                    "sub": settings.VAPID_ADMIN_EMAIL,
                },
                ttl=3600,
                timeout=10,
                requests_session=sessao,
            )

        if response.status_code in (404, 410):
            desativar_inscricao(inscricao)
            return False

        return 200 <= response.status_code < 300

    except WebPushException as erro:
        status = (
            erro.response.status_code
            if erro.response is not None
            else None
        )

        if status in (404, 410):
            desativar_inscricao(inscricao)

            logger.info(
                "Inscrição push expirada. ID: %s",
                inscricao.pk,
            )

        else:
            logger.warning(
                "Falha no envio push. ID: %s, HTTP: %s",
                inscricao.pk,
                status,
            )

        return False

    except (requests.RequestException, OSError, ValueError):
        logger.warning(
            "Erro de comunicação ou configuração push. ID: %s",
            inscricao.pk,
        )

        return False


def enviar_push_para_usuario(usuario):
    inscricoes = PushSubscription.objects.filter(
        usuario=usuario,
        ativa=True,
    )

    resultado = {
        "enviadas": 0,
        "falhas": 0,
    }

    for inscricao in inscricoes.iterator():
        if enviar_push(inscricao):
            resultado["enviadas"] += 1
        else:
            resultado["falhas"] += 1

    return resultado


def agendar_push_das_notificacoes(notificacoes):
    for notificacao, criada in notificacoes:
        if not criada:
            continue

        transaction.on_commit(
            partial(
                enviar_push_para_usuario,
                notificacao.destinatario,
            ),
            robust=True,
        )

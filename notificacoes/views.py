import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_GET
from django.contrib.staticfiles import finders
from django.conf import settings
from django.db import transaction

from usuarios.models import Usuario

from .models import Notificacao, PushSubscription
from .services import marcar_como_visualizado
from .push_validators import validar_endpoint, validar_inscricao


def _notificacoes_do_usuario(usuario):
    notificacoes = Notificacao.objects.filter(destinatario=usuario)
    if usuario.tipo == Usuario.Tipo.ALUNO:
        return notificacoes.filter(atividade__disciplina__alunos=usuario)
    if usuario.tipo == Usuario.Tipo.PROFESSOR or usuario.is_staff:
        return notificacoes.filter(atividade__disciplina__professor=usuario)
    return notificacoes.none()


@login_required
def lista_notificacoes(request):
    notificacoes = (
        _notificacoes_do_usuario(request.user)
        .select_related("atividade", "atividade__disciplina")
        .order_by("visualizada", "-criada_em", "-pk")
    )
    return render(request, "notificacoes/lista.html", {
        "notificacoes": notificacoes,
        "nao_visualizadas": notificacoes.filter(visualizada=False).count(),
    })


@login_required
@require_POST
def visualizar_notificacao(request, notificacao_id):
    get_object_or_404(_notificacoes_do_usuario(request.user), pk=notificacao_id)
    try:
        marcar_como_visualizado(notificacao_id, request.user)
    except Notificacao.DoesNotExist:
        raise Http404("Notificação não encontrada.") from None

    if request.get_preferred_type(["application/json", "text/html"]) == "text/html":
        messages.success(request, "Notificação marcada como lida.")
        return redirect("notificacoes:lista")

    return JsonResponse({
        "success": True,
        "message": "Notificação visualizada",
    })


@require_GET
def service_worker(request):
    caminho = finders.find("js/service-worker.js")

    if not caminho:
        raise Http404("Service Worker não encontrado.")

    response = FileResponse(
        open(caminho, "rb"),
        content_type="application/javascript",
    )

    response["Cache-Control"] = "no-cache"

    return response


@login_required
@require_GET
def chave_publica_vapid(request):
    if not settings.VAPID_PUBLIC_KEY:
        return JsonResponse(
            {"error": "Web Push indisponível."},
            status=503,
        )

    return JsonResponse({
        "public_key": settings.VAPID_PUBLIC_KEY,
    })



@login_required
@require_POST
def inscrever_push(request):
    try:
        dados = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "JSON inválido."},
            status=400,
        )

    if not validar_inscricao(dados):
        return JsonResponse(
            {"error": "Inscrição inválida."},
            status=400,
        )

    with transaction.atomic():
        inscricao, criada = (
            PushSubscription.objects
            .select_for_update()
            .get_or_create(
                endpoint=dados["endpoint"],
                defaults={
                    "usuario": request.user,
                    "p256dh": dados["keys"]["p256dh"],
                    "auth": dados["keys"]["auth"],
                    "ativa": True,
                },
            )
        )

        if inscricao.usuario_id != request.user.pk:
            return JsonResponse(
                {"error": "Inscrição indisponível."},
                status=409,
            )

        if not criada:
            inscricao.p256dh = dados["keys"]["p256dh"]
            inscricao.auth = dados["keys"]["auth"]
            inscricao.ativa = True

            inscricao.save(
                update_fields=[
                    "p256dh",
                    "auth",
                    "ativa",
                    "atualizada_em",
                ]
            )

    request.session["push_subscription_id"] = inscricao.pk

    return JsonResponse(
        {"success": True},
        status=201 if criada else 200,
    )



@login_required
@require_POST
def cancelar_push(request):
    try:
        dados = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "JSON inválido."},
            status=400,
        )

    if not isinstance(dados, dict):
        return JsonResponse(
            {"error": "Dados inválidos."},
            status=400,
        )

    endpoint = dados.get("endpoint")

    if not validar_endpoint(endpoint):
        return JsonResponse(
            {"error": "Endpoint inválido."},
            status=400,
        )

    inscricao = get_object_or_404(
        PushSubscription,
        usuario=request.user,
        endpoint=endpoint,
    )

    if inscricao.ativa:
        inscricao.ativa = False

        inscricao.save(
            update_fields=["ativa", "atualizada_em"]
        )

    if request.session.get("push_subscription_id") == inscricao.pk:
        request.session.pop("push_subscription_id", None)

    return JsonResponse({"success": True})

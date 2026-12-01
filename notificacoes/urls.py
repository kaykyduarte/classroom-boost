from django.urls import path

from . import views

app_name = "notificacoes"

urlpatterns = [
    path("", views.lista_notificacoes, name="lista"),
    path(
        "<int:notificacao_id>/visualizar/",
        views.visualizar_notificacao,
        name="visualizar_notificacao",
    ),
    path(
    "push/chave-publica/",
    views.chave_publica_vapid,
    name="chave_publica_vapid",
    ),
    path(
        "push/inscrever/",
        views.inscrever_push,
        name="inscrever_push",
    ),
    path(
        "push/cancelar/",
        views.cancelar_push,
        name="cancelar_push",
    ),
]

from datetime import timedelta
import base64
import json
from unittest.mock import Mock, patch

import requests
from pywebpush import WebPushException

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from django.conf import settings
from django.shortcuts import resolve_url
from django.db import IntegrityError, transaction

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
)

from atividades.models import Atividade, Disciplina
from notificacoes.models import Notificacao, PushSubscription
from notificacoes.push_services import (
    enviar_push,
    enviar_push_para_usuario,
    SessaoPushSegura,
)
from gamificacao.models import EventoXP, Progresso
from usuarios.models import Usuario

from .services import marcar_como_visualizado, criar_notificacoes_da_atividade
from .push_services import agendar_push_das_notificacoes


class NotificacaoTests(TestCase):
    def setUp(self):
        Usuario = get_user_model()

        self.professor = Usuario.objects.create_user(
            username="professor",
            password="senha-teste",
            tipo=Usuario.Tipo.PROFESSOR,
        )

        self.aluno1 = Usuario.objects.create_user(
            username="aluno1",
            password="senha-teste",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.aluno2 = Usuario.objects.create_user(
            username="aluno2",
            password="senha-teste",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.disciplina = Disciplina.objects.create(
            nome="Estrutura de Dados",
            professor=self.professor,
        )

        self.disciplina.alunos.add(self.aluno1, self.aluno2)

        self.atividade = Atividade.objects.create(
            titulo="Trabalho de Pilhas",
            descricao="Implementar uma pilha em python",
            disciplina=self.disciplina,
            prazo=timezone.now() + timedelta(days=3),
        )

        self.notificacao = Notificacao.objects.create(
            destinatario=self.aluno1,
            atividade=self.atividade,
            tipo=Notificacao.Tipo.NOVA_ATIVIDADE,
            titulo="Nova atividade disponível",
            mensagem="Uma nova atividade foi publicada",
            prioridade=Notificacao.Prioridade.NORMAL,
            visualizada=False,
        )

        self.progresso, _ = Progresso.objects.get_or_create(
            aluno=self.aluno1,
        )


    def test_aluno_visualiza_sua_notificacao(self):
        self.client.force_login(self.aluno1)

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 200)

        self.notificacao.refresh_from_db()

        self.assertTrue(self.notificacao.visualizada)
        self.assertIsNotNone(self.notificacao.visualizada_em)


    def test_aluno_nao_visualiza_notificacao_de_outro(self):
        self.client.force_login(self.aluno2)

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 404)

        self.notificacao.refresh_from_db()

        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)


    def test_visualizacao_idempotente(self):
        self.client.force_login(self.aluno1)

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        primeira_response = self.client.post(url)
        self.assertEqual(primeira_response.status_code, 200)

        self.notificacao.refresh_from_db()
        primeira_visualizacao = self.notificacao.visualizada_em
        self.assertIsNotNone(primeira_visualizacao)

        segunda_response = self.client.post(url)
        self.assertEqual(segunda_response.status_code, 200)

        self.notificacao.refresh_from_db()

        self.assertTrue(self.notificacao.visualizada)
        self.assertEqual(
            self.notificacao.visualizada_em,
            primeira_visualizacao,
        )


    def test_get_nao_permitido(self):
        self.client.force_login(self.aluno1)

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 405)

        self.notificacao.refresh_from_db()

        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)


    def test_usuario_nao_autenticado(self):
        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            f"{resolve_url(settings.LOGIN_URL)}?next={url}",
            fetch_redirect_response=False,
        )

        self.notificacao.refresh_from_db()

        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)


    def test_notificacao_inexistente(self):
        self.client.force_login(self.aluno1)

        id_inexistente = self.notificacao.pk + 1000

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": id_inexistente},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 404)


    def test_post_sem_csrf_bloqueado(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.aluno1)

        url = reverse(
            "notificacoes:visualizar_notificacao",
            kwargs={"notificacao_id": self.notificacao.pk},
        )

        response = cliente.post(url)

        self.assertEqual(response.status_code, 403)

        self.notificacao.refresh_from_db()

        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)

    def test_notificacao_normal_nao_concede_xp(self):
        self.notificacao.prioridade = Notificacao.Prioridade.NORMAL
        self.notificacao.save(update_fields=["prioridade"])

        marcar_como_visualizado(self.notificacao.pk, self.aluno1)

        self.notificacao.refresh_from_db()
        self.progresso.refresh_from_db()

        self.assertTrue(self.notificacao.visualizada)
        self.assertEqual(self.progresso.xp_total, 0)
        self.assertEqual(EventoXP.objects.count(), 0)

    def test_lembretes_importantes_ou_urgentes_nao_concedem_xp(self):
        for tipo in (
            Notificacao.Tipo.LEMBRETE_PRAZO,
            Notificacao.Tipo.LEMBRETE_48H,
            Notificacao.Tipo.LEMBRETE_24H,
        ):
            for prioridade in (
                Notificacao.Prioridade.IMPORTANTE,
                Notificacao.Prioridade.URGENTE,
            ):
                with self.subTest(tipo=tipo, prioridade=prioridade):
                    self.notificacao.tipo = tipo
                    self.notificacao.prioridade = prioridade
                    self.notificacao.visualizada = False
                    self.notificacao.visualizada_em = None
                    self.notificacao.save(update_fields=[
                        "tipo", "prioridade", "visualizada", "visualizada_em",
                    ])

                    marcar_como_visualizado(self.notificacao.pk, self.aluno1)

                    self.notificacao.refresh_from_db()
                    self.progresso.refresh_from_db()
                    self.assertTrue(self.notificacao.visualizada)
                    self.assertIsNotNone(self.notificacao.visualizada_em)
                    self.assertEqual(self.progresso.xp_total, 0)
                    self.assertFalse(EventoXP.objects.exists())

    def test_notificacao_importante_concede_10_xp(self):
        self.notificacao.prioridade = Notificacao.Prioridade.IMPORTANTE
        self.notificacao.save(update_fields=["prioridade"])

        marcar_como_visualizado(self.notificacao.pk, self.aluno1)

        self.notificacao.refresh_from_db()
        self.progresso.refresh_from_db()

        self.assertTrue(self.notificacao.visualizada)
        self.assertEqual(self.progresso.xp_total, 10)
        self.assertEqual(EventoXP.objects.count(), 1)

        evento = EventoXP.objects.get()
        self.assertEqual(evento.progresso_id, self.progresso.pk)
        self.assertEqual(
            evento.codigo,
            EventoXP.Codigo.NOTIFICACAO_IMPORTANTE_VISUALIZADA,
        )
        self.assertEqual(evento.referencia_id, self.notificacao.pk)
        self.assertEqual(evento.quantidade, 10)

    def test_notificacao_urgente_concede_10_xp(self):
        self.notificacao.prioridade = Notificacao.Prioridade.URGENTE
        self.notificacao.save(update_fields=["prioridade"])

        marcar_como_visualizado(self.notificacao.pk, self.aluno1)

        self.notificacao.refresh_from_db()
        self.progresso.refresh_from_db()

        self.assertTrue(self.notificacao.visualizada)
        self.assertEqual(self.progresso.xp_total, 10)
        self.assertEqual(EventoXP.objects.count(), 1)

        evento = EventoXP.objects.get()
        self.assertEqual(evento.progresso_id, self.progresso.pk)
        self.assertEqual(
            evento.codigo,
            EventoXP.Codigo.NOTIFICACAO_IMPORTANTE_VISUALIZADA,
        )
        self.assertEqual(evento.referencia_id, self.notificacao.pk)
        self.assertEqual(evento.quantidade, 10)

    def test_visualizar_duas_vezes_nao_duplica_xp(self):
        self.notificacao.prioridade = Notificacao.Prioridade.IMPORTANTE
        self.notificacao.save(update_fields=["prioridade"])

        marcar_como_visualizado(self.notificacao.pk, self.aluno1)
        marcar_como_visualizado(self.notificacao.pk, self.aluno1)

        self.progresso.refresh_from_db()

        self.assertEqual(self.progresso.xp_total, 10)
        self.assertEqual(EventoXP.objects.count(), 1)

    def test_notificacao_de_outro_aluno_nao_concede_xp(self):
        self.notificacao.prioridade = Notificacao.Prioridade.IMPORTANTE
        self.notificacao.save(update_fields=["prioridade"])

        progresso_aluno2, _ = Progresso.objects.get_or_create(
            aluno=self.aluno2,
        )

        with self.assertRaises(Notificacao.DoesNotExist):
            marcar_como_visualizado(
                self.notificacao.pk,
                self.aluno2,
            )

        self.notificacao.refresh_from_db()
        self.progresso.refresh_from_db()
        progresso_aluno2.refresh_from_db()

        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)
        self.assertEqual(self.progresso.xp_total, 0)
        self.assertEqual(progresso_aluno2.xp_total, 0)
        self.assertEqual(EventoXP.objects.count(), 0)


class ListaNotificacoesViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.professor = Usuario.objects.create_user(username="professor", tipo="PROFESSOR")
        cls.aluno = Usuario.objects.create_user(username="aluno", tipo="ALUNO")
        cls.aluno2 = Usuario.objects.create_user(username="aluno2", tipo="ALUNO")
        cls.disciplina = Disciplina.objects.create(nome="Estrutura de Dados", professor=cls.professor)
        cls.disciplina.alunos.add(cls.aluno, cls.aluno2)
        cls.outra_disciplina = Disciplina.objects.create(nome="Outra disciplina", professor=cls.professor)
        cls.atividade = Atividade.objects.create(
            titulo="Trabalho de Pilhas", disciplina=cls.disciplina,
            prazo=timezone.now() + timedelta(hours=12),
        )
        atividade_lida = Atividade.objects.create(
            titulo="Trabalho de Filas", disciplina=cls.disciplina,
            prazo=timezone.now() + timedelta(days=3),
        )
        atividade_oculta = Atividade.objects.create(
            titulo="Atividade de turma sem matrícula", disciplina=cls.outra_disciplina,
            prazo=timezone.now() + timedelta(days=3),
        )
        cls.notificacao = Notificacao.objects.create(
            destinatario=cls.aluno, atividade=cls.atividade,
            tipo=Notificacao.Tipo.NOVA_ATIVIDADE, prioridade=Notificacao.Prioridade.URGENTE,
            titulo="Aviso urgente do aluno", mensagem="Uma nova atividade foi publicada.",
        )
        cls.lida = Notificacao.objects.create(
            destinatario=cls.aluno, atividade=atividade_lida,
            tipo=Notificacao.Tipo.NOVA_ATIVIDADE, prioridade=Notificacao.Prioridade.NORMAL,
            titulo="Aviso já visualizado", mensagem="Uma atividade anterior.",
            visualizada=True, visualizada_em=timezone.now(),
        )
        cls.aviso_outro_aluno = Notificacao.objects.create(
            destinatario=cls.aluno2, atividade=cls.atividade,
            tipo=Notificacao.Tipo.NOVA_ATIVIDADE, prioridade=Notificacao.Prioridade.URGENTE,
            titulo="Aviso privado de outro aluno", mensagem="Mensagem privada.",
        )
        cls.oculta = Notificacao.objects.create(
            destinatario=cls.aluno, atividade=atividade_oculta,
            tipo=Notificacao.Tipo.NOVA_ATIVIDADE, titulo="Aviso de turma sem matrícula",
            mensagem="Aviso que não deve aparecer.",
        )

    def setUp(self):
        self.url = reverse("notificacoes:lista")
        self.url_marcar = reverse(
            "notificacoes:visualizar_notificacao", kwargs={"notificacao_id": self.notificacao.pk},
        )

    def test_listagem_exige_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"{reverse('usuarios:login')}?next={self.url}")

    def test_listagem_exibe_apenas_avisos_do_usuario_em_turmas_atuais(self):
        self.client.force_login(self.aluno)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "notificacoes/lista.html")
        self.assertQuerySetEqual(response.context["notificacoes"], [self.notificacao, self.lida])
        self.assertEqual(response.context["nao_visualizadas"], 1)
        self.assertContains(response, self.notificacao.titulo)
        self.assertContains(response, self.lida.titulo)
        self.assertNotContains(response, self.aviso_outro_aluno.titulo)
        self.assertNotContains(response, self.oculta.titulo)
        self.assertContains(response, reverse("atividades:detalhe", kwargs={"atividade_id": self.atividade.pk}))
        self.assertContains(response, 'src="/static/js/notificacoes.js"')
        self.assertContains(response, f'action="{self.url_marcar}"')
        url_lida = reverse("notificacoes:visualizar_notificacao", kwargs={"notificacao_id": self.lida.pk})
        self.assertNotContains(response, f'action="{url_lida}"')

    def test_abrir_lista_nao_marca_avisos_nem_concede_xp(self):
        self.client.force_login(self.aluno)

        self.client.get(self.url)

        self.notificacao.refresh_from_db()
        self.assertFalse(self.notificacao.visualizada)
        self.assertIsNone(self.notificacao.visualizada_em)
        self.assertFalse(EventoXP.objects.exists())
        self.assertFalse(Progresso.objects.exists())

    def test_usuario_sem_avisos_ve_lista_vazia(self):
        self.client.force_login(self.professor)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["nao_visualizadas"], 0)
        self.assertContains(response, "Você ainda não tem notificações.")

    def test_post_json_marca_aviso_e_concede_xp_uma_unica_vez(self):
        self.client.force_login(self.aluno)

        primeira = self.client.post(self.url_marcar, HTTP_ACCEPT="application/json")
        self.notificacao.refresh_from_db()
        primeira_data = self.notificacao.visualizada_em
        segunda = self.client.post(self.url_marcar, HTTP_ACCEPT="application/json")

        self.assertEqual(primeira.status_code, 200)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(primeira.json(), {"success": True, "message": "Notificação visualizada"})
        self.notificacao.refresh_from_db()
        self.assertTrue(self.notificacao.visualizada)
        self.assertIsNotNone(primeira_data)
        self.assertEqual(self.notificacao.visualizada_em, primeira_data)
        self.assertEqual(Progresso.objects.get(aluno=self.aluno).xp_total, 10)
        self.assertEqual(EventoXP.objects.count(), 1)

    def test_formulario_html_retorna_a_lista_com_contador_atualizado(self):
        self.client.force_login(self.aluno)

        response = self.client.post(
            self.url_marcar,
            HTTP_ACCEPT="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            follow=True,
        )

        self.assertRedirects(response, self.url)
        self.assertEqual(response.context["nao_visualizadas"], 0)
        self.assertContains(response, "Notificação marcada como lida.")
        self.assertNotContains(response, f'action="{self.url_marcar}"')
        self.assertEqual(Progresso.objects.get(aluno=self.aluno).xp_total, 10)

    def test_aluno_removido_nao_visualiza_aviso_nem_recebe_xp(self):
        self.disciplina.alunos.remove(self.aluno)
        self.client.force_login(self.aluno)

        response = self.client.post(self.url_marcar)

        self.assertEqual(response.status_code, 404)
        self.notificacao.refresh_from_db()
        self.assertFalse(self.notificacao.visualizada)
        self.assertFalse(EventoXP.objects.exists())
        self.assertFalse(Progresso.objects.exists())

    def test_aluno_nao_marca_aviso_de_outro_destinatario(self):
        self.client.force_login(self.aluno2)

        response = self.client.post(self.url_marcar, HTTP_ACCEPT="application/json")

        self.assertEqual(response.status_code, 404)
        self.notificacao.refresh_from_db()
        self.assertFalse(self.notificacao.visualizada)
        self.assertFalse(EventoXP.objects.exists())

    def test_formulario_com_csrf_valido_permite_leitura(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.aluno)
        cliente.get(self.url)

        response = cliente.post(
            self.url_marcar,
            data={"csrfmiddlewaretoken": cliente.cookies[settings.CSRF_COOKIE_NAME].value},
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.notificacao.refresh_from_db()
        self.assertTrue(self.notificacao.visualizada)

    def test_painel_tem_link_para_lista_e_aviso(self):
        self.client.force_login(self.aluno)

        response = self.client.get(reverse("usuarios:painel"))

        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, f'href="{self.url}#notificacao-{self.notificacao.pk}"')


class PushSubscriptionModelTests(TestCase):

    def setUp(self):
        self.aluno = Usuario.objects.create_user(
            username="aluno_push",
            password="senha_teste",
            tipo=Usuario.Tipo.ALUNO,
        )

    def criar_inscricao(self, endpoint="https://push.example.com/1"):
        return PushSubscription.objects.create(
            usuario=self.aluno,
            endpoint=endpoint,
            p256dh="chave_publica_teste",
            auth="segredo_teste",
        )

    def test_criar_inscricao(self):
        inscricao = self.criar_inscricao()

        self.assertIsNotNone(inscricao.pk)
        self.assertEqual(inscricao.usuario, self.aluno)
        self.assertEqual(
            inscricao.endpoint,
            "https://push.example.com/1",
        )
        self.assertEqual(inscricao.p256dh, "chave_publica_teste")
        self.assertEqual(inscricao.auth, "segredo_teste")

        self.assertTrue(
            PushSubscription.objects.filter(pk=inscricao.pk).exists()
        )

    def test_multiplas_inscricoes_por_usuario(self):
        self.criar_inscricao("https://push.example.com/1")
        self.criar_inscricao("https://push.example.com/2")
        self.criar_inscricao("https://push.example.com/3")

        self.assertEqual(
            self.aluno.push_subscriptions.count(),
            3,
        )

    def test_endpoint_duplicado(self):
        self.criar_inscricao()

        outro_aluno = Usuario.objects.create_user(
            username="outro_aluno_push",
            tipo=Usuario.Tipo.ALUNO,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PushSubscription.objects.create(
                    usuario=outro_aluno,
                    endpoint="https://push.example.com/1",
                    p256dh="outra_chave",
                    auth="outro_segredo",
                )

        self.assertEqual(PushSubscription.objects.count(), 1)

    def test_inscricao_ativa_por_padrao(self):
        inscricao = self.criar_inscricao()

        self.assertTrue(inscricao.ativa)

    def test_atualizada_em(self):
        inscricao = self.criar_inscricao()

        data_criacao = inscricao.criada_em
        data_anterior = timezone.now() - timedelta(days=1)

        PushSubscription.objects.filter(pk=inscricao.pk).update(
            atualizada_em=data_anterior,
        )

        inscricao.refresh_from_db()

        inscricao.ativa = False
        inscricao.save()
        inscricao.refresh_from_db()

        self.assertGreater(
            inscricao.atualizada_em,
            data_anterior,
        )
        self.assertEqual(inscricao.criada_em, data_criacao)
        self.assertFalse(inscricao.ativa)

    def test_exclusao_em_cascata(self):
        self.criar_inscricao("https://push.example.com/1")
        self.criar_inscricao("https://push.example.com/2")

        usuario_id = self.aluno.pk
        self.aluno.delete()

        self.assertFalse(
            PushSubscription.objects.filter(
                usuario_id=usuario_id,
            ).exists()
        )

    def test_str(self):
        inscricao = self.criar_inscricao()

        self.assertEqual(
            str(inscricao),
            f"Inscrição push do usuário {self.aluno.pk} — ativa",
        )

        inscricao.ativa = False
        inscricao.save()

        self.assertEqual(
            str(inscricao),
            f"Inscrição push do usuário {self.aluno.pk} — inativa",
        )



class PushTestBase(TestCase):

    def setUp(self):
        self.aluno = Usuario.objects.create_user(
            username="aluno_webpush",
            password="senha_teste",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.outro_aluno = Usuario.objects.create_user(
            username="outro_aluno_webpush",
            password="senha_teste",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.client.force_login(self.aluno)

        chave_publica = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(
                Encoding.X962,
                PublicFormat.UncompressedPoint,
            )
        )

        self.dados = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/teste",
            "keys": {
                "p256dh": self.codificar(chave_publica),
                "auth": self.codificar(b"a" * 16),
            },
        }

        self.url_inscrever = reverse(
            "notificacoes:inscrever_push"
        )

        self.url_cancelar = reverse(
            "notificacoes:cancelar_push"
        )

    @staticmethod
    def codificar(dados):
        return (
            base64.urlsafe_b64encode(dados)
            .decode("ascii")
            .rstrip("=")
        )

    def post_json(self, url, dados, client=None):
        client = client if client is not None else self.client

        return client.post(
            url,
            data=json.dumps(dados),
            content_type="application/json",
        )

    def criar_inscricao(self, usuario=None, ativa=True):
        return PushSubscription.objects.create(
            usuario=usuario or self.aluno,
            endpoint=self.dados["endpoint"],
            p256dh=self.dados["keys"]["p256dh"],
            auth=self.dados["keys"]["auth"],
            ativa=ativa,
        )



class ServiceWorkerTests(TestCase):

    def setUp(self):
        self.url = reverse("service_worker")

    def test_service_worker_retorna_200(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

    def test_service_worker_conteudo_javascript(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response["Content-Type"],
            "application/javascript",
        )

        conteudo = b"".join(response.streaming_content)

        self.assertIn(b"push", conteudo)
        self.assertIn(b"notificationclick", conteudo)

    def test_service_worker_sem_autenticacao(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

    def test_service_worker_bloqueia_post(self):
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 405)



class VapidPublicKeyTests(PushTestBase):

    @override_settings(
        VAPID_PUBLIC_KEY="chave_publica_teste",
        VAPID_PRIVATE_KEY="chave_privada_teste",
    )
    def test_retorna_somente_chave_publica(self):
        response = self.client.get(
            reverse("notificacoes:chave_publica_vapid")
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            {"public_key": "chave_publica_teste"},
        )

    def test_exige_autenticacao(self):
        self.client.logout()

        response = self.client.get(
            reverse("notificacoes:chave_publica_vapid")
        )

        self.assertEqual(response.status_code, 302)

    @override_settings(VAPID_PUBLIC_KEY="")
    def test_chave_nao_configurada(self):
        response = self.client.get(
            reverse("notificacoes:chave_publica_vapid")
        )

        self.assertEqual(response.status_code, 503)



class PushSubscriptionViewTests(PushTestBase):

    def test_cria_inscricao_valida(self):
        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 201)

        inscricao = PushSubscription.objects.get()

        self.assertEqual(inscricao.usuario, self.aluno)
        self.assertEqual(
            inscricao.endpoint,
            self.dados["endpoint"],
        )
        self.assertEqual(
            inscricao.p256dh,
            self.dados["keys"]["p256dh"],
        )
        self.assertEqual(
            inscricao.auth,
            self.dados["keys"]["auth"],
        )
        self.assertTrue(inscricao.ativa)

    def test_nao_duplica_inscricao(self):
        self.criar_inscricao()

        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            PushSubscription.objects.count(),
            1,
        )

    def test_reativa_inscricao_inativa(self):
        inscricao = self.criar_inscricao(ativa=False)

        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(inscricao.ativa)
        self.assertEqual(
            PushSubscription.objects.count(),
            1,
        )

    def test_impede_apropriacao_de_inscricao(self):
        inscricao = self.criar_inscricao(
            usuario=self.outro_aluno,
            ativa=False,
        )

        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            inscricao.usuario,
            self.outro_aluno,
        )
        self.assertFalse(inscricao.ativa)
        self.assertEqual(
            PushSubscription.objects.count(),
            1,
        )

    def test_rejeita_json_invalido(self):
        response = self.client.post(
            self.url_inscrever,
            data="{json_invalido",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            PushSubscription.objects.count(),
            0,
        )

    def test_rejeita_endpoint_malicioso(self):
        endpoints = [
            "http://localhost:8000/admin/",
            "https://127.0.0.1/admin/",
            "https://192.168.0.1/",
            "https://169.254.169.254/",
            "https://site-malicioso.com/",
            "https://fcm.googleapis.com.site-malicioso.com/",
            "https://fcm.googleapis.com@site-malicioso.com/",
            "https://fcm.googleapis.com:8080/teste",
            "http://fcm.googleapis.com/teste",
            "https://fcm.googleapis.com/",
            "",
            None,
        ]

        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                dados = {
                    **self.dados,
                    "endpoint": endpoint,
                }

                response = self.post_json(
                    self.url_inscrever,
                    dados,
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assertEqual(
            PushSubscription.objects.count(),
            0,
        )

    def test_rejeita_chaves_invalidas(self):
        casos = [
            {},
            {"p256dh": "", "auth": ""},
            {"p256dh": "invalida", "auth": "invalida"},
            {
                "p256dh": self.dados["keys"]["p256dh"],
                "auth": "invalida",
            },
            {
                "p256dh": "invalida",
                "auth": self.dados["keys"]["auth"],
            },
            {
                "p256dh": self.codificar(b"\x03" + b"a" * 64),
                "auth": self.dados["keys"]["auth"],
            },
            None,
        ]

        for chaves in casos:
            with self.subTest(chaves=chaves):
                dados = {
                    **self.dados,
                    "keys": chaves,
                }

                response = self.post_json(
                    self.url_inscrever,
                    dados,
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assertEqual(
            PushSubscription.objects.count(),
            0,
        )

    def test_exige_autenticacao(self):
        self.client.logout()

        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            PushSubscription.objects.count(),
            0,
        )

    def test_exige_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.aluno)

        response = self.post_json(
            self.url_inscrever,
            self.dados,
            client=client,
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            PushSubscription.objects.count(),
            0,
        )

    def test_bloqueia_get(self):
        response = self.client.get(self.url_inscrever)

        self.assertEqual(response.status_code, 405)



class PushCancellationViewTests(PushTestBase):

    def test_desativa_inscricao_propria(self):
        inscricao = self.criar_inscricao()

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": inscricao.endpoint},
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(inscricao.ativa)

    def test_impede_cancelamento_de_inscricao_alheia(self):
        inscricao = self.criar_inscricao(
            usuario=self.outro_aluno,
        )

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": inscricao.endpoint},
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 404)
        self.assertTrue(inscricao.ativa)

    def test_cancelamento_idempotente(self):
        inscricao = self.criar_inscricao()

        dados = {"endpoint": inscricao.endpoint}

        primeira = self.post_json(
            self.url_cancelar,
            dados,
        )

        inscricao.refresh_from_db()
        data_atualizacao = inscricao.atualizada_em

        segunda = self.post_json(
            self.url_cancelar,
            dados,
        )

        inscricao.refresh_from_db()

        self.assertEqual(primeira.status_code, 200)
        self.assertEqual(segunda.status_code, 200)
        self.assertFalse(inscricao.ativa)

        self.assertEqual(
            inscricao.atualizada_em,
            data_atualizacao,
        )

    def test_rejeita_endpoint_invalido(self):
        response = self.post_json(
            self.url_cancelar,
            {"endpoint": "http://localhost:8000/"},
        )

        self.assertEqual(response.status_code, 400)

    def test_exige_autenticacao(self):
        inscricao = self.criar_inscricao()

        self.client.logout()

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": inscricao.endpoint},
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(inscricao.ativa)

    def test_exige_csrf(self):
        inscricao = self.criar_inscricao()

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.aluno)

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": inscricao.endpoint},
            client=client,
        )

        inscricao.refresh_from_db()

        self.assertEqual(response.status_code, 403)
        self.assertTrue(inscricao.ativa)

    def test_bloqueia_get(self):
        response = self.client.get(self.url_cancelar)

        self.assertEqual(response.status_code, 405)


@override_settings(
    VAPID_PUBLIC_KEY="chave_publica_teste",
    VAPID_PRIVATE_KEY="private_key_teste.pem",
    VAPID_ADMIN_EMAIL="mailto:teste@example.com",
)
class PushServiceTests(PushTestBase):

    @patch("notificacoes.push_services.webpush")
    def test_envio_com_sucesso(self, mock_webpush):
        inscricao = self.criar_inscricao()

        mock_webpush.return_value.status_code = 201

        resultado = enviar_push(inscricao)

        self.assertTrue(resultado)
        mock_webpush.assert_called_once()

        inscricao.refresh_from_db()
        self.assertTrue(inscricao.ativa)

    @patch("notificacoes.push_services.webpush")
    def test_nao_envia_inscricao_inativa(self, mock_webpush):
        inscricao = self.criar_inscricao(ativa=False)

        self.assertFalse(enviar_push(inscricao))
        mock_webpush.assert_not_called()

    @patch("notificacoes.push_services.webpush")
    def test_desativa_inscricao_expirada(self, mock_webpush):
        inscricao = self.criar_inscricao()

        for status in (404, 410):
            with self.subTest(status=status):
                inscricao.ativa = True
                inscricao.save()

                response = Mock(status_code=status)

                mock_webpush.side_effect = WebPushException(
                    "Inscrição expirada",
                    response=response,
                )

                self.assertFalse(enviar_push(inscricao))

                inscricao.refresh_from_db()
                self.assertFalse(inscricao.ativa)

    @patch("notificacoes.push_services.webpush")
    def test_mantem_inscricao_em_falha_temporaria(
        self, mock_webpush
    ):
        inscricao = self.criar_inscricao()

        for status in (429, 500, 503):
            with self.subTest(status=status):
                response = Mock(status_code=status)

                mock_webpush.side_effect = WebPushException(
                    "Falha temporária",
                    response=response,
                )

                self.assertFalse(enviar_push(inscricao))

                inscricao.refresh_from_db()
                self.assertTrue(inscricao.ativa)

    @patch("notificacoes.push_services.webpush")
    def test_trata_timeout(self, mock_webpush):
        inscricao = self.criar_inscricao()

        mock_webpush.side_effect = requests.Timeout()

        self.assertFalse(enviar_push(inscricao))

        inscricao.refresh_from_db()
        self.assertTrue(inscricao.ativa)

    @patch("notificacoes.push_services.webpush")
    def test_bloqueia_endpoint_invalido(self, mock_webpush):
        inscricao = self.criar_inscricao()

        inscricao.endpoint = "https://127.0.0.1/admin/"
        inscricao.save()

        self.assertFalse(enviar_push(inscricao))
        mock_webpush.assert_not_called()

    @override_settings(VAPID_PRIVATE_KEY="")
    @patch("notificacoes.push_services.webpush")
    def test_configuracao_vapid_incompleta(self, mock_webpush):
        inscricao = self.criar_inscricao()

        self.assertFalse(enviar_push(inscricao))
        mock_webpush.assert_not_called()

    @patch("notificacoes.push_services.webpush")
    def test_envia_apenas_para_inscricoes_ativas_do_usuario(
        self, mock_webpush
    ):
        self.criar_inscricao()

        PushSubscription.objects.create(
            usuario=self.aluno,
            endpoint="https://fcm.googleapis.com/teste2",
            p256dh=self.dados["keys"]["p256dh"],
            auth=self.dados["keys"]["auth"],
        )

        PushSubscription.objects.create(
            usuario=self.aluno,
            endpoint="https://fcm.googleapis.com/teste3",
            p256dh=self.dados["keys"]["p256dh"],
            auth=self.dados["keys"]["auth"],
            ativa=False,
        )

        PushSubscription.objects.create(
            usuario=self.outro_aluno,
            endpoint="https://fcm.googleapis.com/teste4",
            p256dh=self.dados["keys"]["p256dh"],
            auth=self.dados["keys"]["auth"],
        )

        mock_webpush.return_value.status_code = 201

        resultado = enviar_push_para_usuario(self.aluno)

        self.assertEqual(resultado["enviadas"], 2)
        self.assertEqual(resultado["falhas"], 0)
        self.assertEqual(mock_webpush.call_count, 2)

    @patch("notificacoes.push_services.webpush")
    def test_usuario_sem_inscricoes(self, mock_webpush):
        resultado = enviar_push_para_usuario(self.aluno)

        self.assertEqual(
            resultado,
            {"enviadas": 0, "falhas": 0},
        )

        mock_webpush.assert_not_called()

    @patch("notificacoes.push_services.webpush")
    def test_payload_nao_expoe_dados_privados(
        self, mock_webpush
    ):
        inscricao = self.criar_inscricao()

        mock_webpush.return_value.status_code = 201

        enviar_push(inscricao)

        payload = json.loads(
            mock_webpush.call_args.kwargs["data"]
        )

        self.assertEqual(
            payload,
            {
                "titulo": "Classroom Boost",
                "mensagem": "Você possui uma nova notificação.",
            },
        )

    @patch("requests.Session.request")
    def test_bloqueia_redirecionamentos(self, mock_request):
        with SessaoPushSegura() as sessao:
            sessao.get(
                "https://fcm.googleapis.com/teste",
                allow_redirects=True,
            )

        self.assertFalse(
            mock_request.call_args.kwargs["allow_redirects"]
        )

    @patch("notificacoes.push_services.webpush")
    def test_redirecionamento_nao_e_sucesso(self, mock_webpush):
        inscricao = self.criar_inscricao()

        mock_webpush.return_value.status_code = 302

        self.assertFalse(enviar_push(inscricao))

        inscricao.refresh_from_db()
        self.assertTrue(inscricao.ativa)


class PushSessionTests(PushTestBase):

    def test_nova_inscricao_vinculada_a_sessao(self):
        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 201)

        inscricao = PushSubscription.objects.get(
            endpoint=self.dados["endpoint"],
        )

        self.assertEqual(
            self.client.session["push_subscription_id"],
            inscricao.pk,
        )

    def test_reativacao_vincula_inscricao_a_sessao(self):
        inscricao = self.criar_inscricao(ativa=False)

        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 200)

        inscricao.refresh_from_db()

        self.assertTrue(inscricao.ativa)

        self.assertEqual(
            self.client.session["push_subscription_id"],
            inscricao.pk,
        )

    def test_cancelamento_remove_referencia_da_sessao(self):
        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 201)

        inscricao = PushSubscription.objects.get(
            endpoint=self.dados["endpoint"],
        )

        self.assertEqual(
            self.client.session["push_subscription_id"],
            inscricao.pk,
        )

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": inscricao.endpoint},
        )

        self.assertEqual(response.status_code, 200)

        inscricao.refresh_from_db()

        self.assertFalse(inscricao.ativa)

        self.assertNotIn(
            "push_subscription_id",
            self.client.session,
        )

    def test_cancelar_outra_inscricao_preserva_sessao(self):
        response = self.post_json(
            self.url_inscrever,
            self.dados,
        )

        self.assertEqual(response.status_code, 201)

        inscricao_atual = PushSubscription.objects.get(
            endpoint=self.dados["endpoint"],
        )

        outra_inscricao = PushSubscription.objects.create(
            usuario=self.aluno,
            endpoint="https://fcm.googleapis.com/outro-dispositivo",
            p256dh=self.dados["keys"]["p256dh"],
            auth=self.dados["keys"]["auth"],
        )

        response = self.post_json(
            self.url_cancelar,
            {"endpoint": outra_inscricao.endpoint},
        )

        self.assertEqual(response.status_code, 200)

        inscricao_atual.refresh_from_db()
        outra_inscricao.refresh_from_db()

        self.assertTrue(inscricao_atual.ativa)
        self.assertFalse(outra_inscricao.ativa)

        self.assertEqual(
            self.client.session["push_subscription_id"],
            inscricao_atual.pk,
        )


class PushSchedulingTests(TransactionTestCase):

    def setUp(self):
        self.professor = Usuario.objects.create_user(
            username="professor_agendamento",
            tipo=Usuario.Tipo.PROFESSOR,
        )

        self.aluno1 = Usuario.objects.create_user(
            username="aluno1_agendamento",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.aluno2 = Usuario.objects.create_user(
            username="aluno2_agendamento",
            tipo=Usuario.Tipo.ALUNO,
        )

        self.disciplina = Disciplina.objects.create(
            nome="Estrutura de Dados",
            professor=self.professor,
        )

        self.disciplina.alunos.add(
            self.aluno1,
            self.aluno2,
        )

        self.atividade = Atividade.objects.create(
            titulo="Trabalho de Pilhas",
            disciplina=self.disciplina,
            prazo=timezone.now() + timedelta(days=3),
        )

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_envio_ocorre_somente_apos_commit(self, mock_envio):

        with transaction.atomic():
            notificacoes = criar_notificacoes_da_atividade(
                self.atividade,
            )

            agendar_push_das_notificacoes(notificacoes)

            mock_envio.assert_not_called()

        self.assertEqual(mock_envio.call_count, 2)

        self.assertCountEqual(
            [
                chamada.args[0].pk
                for chamada in mock_envio.call_args_list
            ],
            [self.aluno1.pk, self.aluno2.pk],
        )

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_notificacao_existente_nao_dispara_novo_push(
        self, mock_envio
    ):

        with transaction.atomic():
            notificacoes = criar_notificacoes_da_atividade(
                self.atividade,
            )

            agendar_push_das_notificacoes(notificacoes)

        self.assertEqual(mock_envio.call_count, 2)

        mock_envio.reset_mock()

        with transaction.atomic():
            notificacoes = criar_notificacoes_da_atividade(
                self.atividade,
            )

            agendar_push_das_notificacoes(notificacoes)

        self.assertEqual(Notificacao.objects.count(), 2)

        mock_envio.assert_not_called()

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_falha_em_um_callback_preserva_demais_envios(
        self, mock_envio
    ):

        mock_envio.side_effect = [
            RuntimeError("Falha simulada no envio"),
            {"enviadas": 1, "falhas": 0},
        ]

        with self.assertLogs(
            "django.db.backends.base",
            level="ERROR",
        ):
            with transaction.atomic():
                notificacoes = criar_notificacoes_da_atividade(
                    self.atividade,
                )

                agendar_push_das_notificacoes(notificacoes)

        self.assertEqual(mock_envio.call_count, 2)
        self.assertEqual(Notificacao.objects.count(), 2)

        self.assertTrue(
            Atividade.objects.filter(
                pk=self.atividade.pk,
            ).exists()
        )


class LembretesPrazoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.professor = Usuario.objects.create_user(username="prof_lembrete", tipo="PROFESSOR")
        cls.aluno = Usuario.objects.create_user(username="aluno_lembrete", tipo="ALUNO")
        cls.outro = Usuario.objects.create_user(username="outro_lembrete", tipo="ALUNO")
        cls.disciplina = Disciplina.objects.create(nome="IA", professor=cls.professor)
        cls.disciplina.alunos.add(cls.aluno)
        cls.agora = timezone.now()
        cls.atividade = Atividade.objects.create(titulo="Projeto", disciplina=cls.disciplina,
                                               prazo=cls.agora + timedelta(hours=36))

    def gerar(self, agora=None):
        from .lembretes import gerar_lembretes
        return gerar_lembretes(agora=self.agora if agora is None else agora, enviar_push=False)

    def test_janelas_e_idempotencia(self):
        self.assertEqual(self.gerar(), 1)
        self.assertEqual(self.gerar(), 0)
        self.assertEqual(self.gerar(self.agora + timedelta(hours=12)), 1)
        self.assertEqual(self.gerar(self.agora + timedelta(hours=12)), 0)
        self.assertCountEqual(Notificacao.objects.values_list("tipo", flat=True),
                              [Notificacao.Tipo.LEMBRETE_48H, Notificacao.Tipo.LEMBRETE_24H])
        self.assertFalse(Notificacao.objects.filter(destinatario=self.outro).exists())

    def test_conclusao_impede_novos_lembretes(self):
        from atividades.models import ConclusaoAtividade
        self.assertEqual(self.gerar(), 1)
        ConclusaoAtividade.objects.create(aluno=self.aluno, atividade=self.atividade)
        self.assertEqual(self.gerar(self.agora + timedelta(hours=20)), 0)
        self.assertEqual(Notificacao.objects.count(), 1)

    def test_prazos_fora_da_janela(self):
        self.assertEqual(self.gerar(self.agora - timedelta(hours=13)), 0)
        self.assertEqual(self.gerar(self.agora + timedelta(hours=36)), 0)
        self.assertFalse(Notificacao.objects.exists())

    def test_remocao_de_matricula_impede_lembrete(self):
        self.disciplina.alunos.remove(self.aluno)
        self.assertEqual(self.gerar(), 0)

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_push_apenas_para_lembrete_novo(self, mock_envio):
        from .lembretes import gerar_lembretes
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(gerar_lembretes(agora=self.agora), 1)
            self.assertEqual(gerar_lembretes(agora=self.agora), 0)
        mock_envio.assert_called_once_with(self.aluno)

    def test_comando_sem_push(self):
        from django.core.management import call_command
        from io import StringIO
        saida = StringIO()
        call_command("gerar_lembretes", "--sem-push", stdout=saida)
        self.assertIn("Lembretes criados: 1", saida.getvalue())

    def test_limites_exatos_das_janelas(self):
        casos = [
            (timedelta(hours=49), None),
            (timedelta(hours=48), Notificacao.Tipo.LEMBRETE_48H),
            (timedelta(hours=24, microseconds=1), Notificacao.Tipo.LEMBRETE_48H),
            (timedelta(hours=24), Notificacao.Tipo.LEMBRETE_24H),
            (timedelta(microseconds=1), Notificacao.Tipo.LEMBRETE_24H),
            (timedelta(0), None),
            (timedelta(microseconds=-1), None),
        ]
        for restante, esperado in casos:
            with self.subTest(restante=restante):
                Notificacao.objects.all().delete()
                self.atividade.prazo = self.agora + restante
                self.atividade.save(update_fields=["prazo"])
                self.assertEqual(self.gerar(), int(esperado is not None))
                if esperado is not None:
                    aviso = Notificacao.objects.get()
                    self.assertEqual(aviso.tipo, esperado)
                    prioridade = (
                        Notificacao.Prioridade.URGENTE
                        if esperado == Notificacao.Tipo.LEMBRETE_24H
                        else Notificacao.Prioridade.IMPORTANTE
                    )
                    self.assertEqual(aviso.prioridade, prioridade)

    def test_ignora_inativos_e_perfis_nao_aluno(self):
        self.disciplina.alunos.add(self.professor, self.outro)
        self.outro.is_active = False
        self.outro.save(update_fields=["is_active"])
        self.assertEqual(self.gerar(), 1)
        self.assertEqual(Notificacao.objects.get().destinatario, self.aluno)

    def test_conclusao_bloqueia_apenas_lembretes_do_proprio_aluno(self):
        from atividades.models import ConclusaoAtividade

        self.disciplina.alunos.add(self.outro)
        ConclusaoAtividade.objects.create(aluno=self.aluno, atividade=self.atividade)
        self.assertEqual(self.gerar(), 1)
        self.assertEqual(Notificacao.objects.get().destinatario, self.outro)

    def test_lembretes_de_atividades_distintas_nao_se_confundem(self):
        outra = Atividade.objects.create(
            titulo="Outra tarefa", disciplina=self.disciplina,
            prazo=self.agora + timedelta(hours=36),
        )
        self.assertEqual(self.gerar(), 2)
        self.assertEqual(self.gerar(), 0)
        self.assertCountEqual(
            Notificacao.objects.values_list("atividade_id", flat=True),
            [self.atividade.pk, outra.pk],
        )

    def test_visualizar_lembretes_gerados_nao_concede_xp(self):
        self.gerar()
        self.gerar(self.agora + timedelta(hours=12))
        for aviso in Notificacao.objects.all():
            marcar_como_visualizado(aviso.pk, self.aluno)
        self.assertEqual(Notificacao.objects.filter(visualizada=True).count(), 2)
        self.assertFalse(EventoXP.objects.exists())
        self.assertFalse(Progresso.objects.filter(xp_total__gt=0).exists())

    def test_revalida_prazo_antes_de_criar_avisos(self):
        from .lembretes import gerar_lembretes

        with patch("notificacoes.lembretes.timezone.now") as agora:
            agora.side_effect = [self.agora, self.atividade.prazo]
            self.assertEqual(gerar_lembretes(enviar_push=False), 0)
        self.assertFalse(Notificacao.objects.exists())

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_comando_padrao_agenda_push_so_apos_commit_e_nao_repete(self, envio):
        from django.core.management import call_command
        from io import StringIO

        saida = StringIO()
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            call_command("gerar_lembretes", stdout=saida)
            envio.assert_not_called()
        self.assertEqual(len(callbacks), 1)
        envio.assert_called_once_with(self.aluno)
        self.assertIn("Lembretes criados: 1", saida.getvalue())
        envio.reset_mock()
        with self.captureOnCommitCallbacks(execute=True) as repetidos:
            call_command("gerar_lembretes", stdout=StringIO())
        self.assertEqual(repetidos, [])
        envio.assert_not_called()

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_sem_push_nao_agenda_callbacks_nem_reenvia_avisos_existentes(self, envio):
        from django.core.management import call_command
        from io import StringIO
        from .lembretes import gerar_lembretes

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            call_command("gerar_lembretes", "--sem-push", stdout=StringIO())
            self.assertEqual(gerar_lembretes(agora=self.agora), 0)
        self.assertEqual(callbacks, [])
        self.assertEqual(Notificacao.objects.count(), 1)
        envio.assert_not_called()


class LembretesTransacaoTests(TransactionTestCase):
    def setUp(self):
        self.professor = Usuario.objects.create_user(username="prof_transacao", tipo="PROFESSOR")
        self.aluno = Usuario.objects.create_user(username="aluno_transacao", tipo="ALUNO")
        self.disciplina = Disciplina.objects.create(nome="Transações", professor=self.professor)
        self.disciplina.alunos.add(self.aluno)
        self.agora = timezone.now()
        self.atividade = Atividade.objects.create(
            titulo="Projeto", disciplina=self.disciplina,
            prazo=self.agora + timedelta(hours=36),
        )

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_commit_real_dispara_push_somente_apos_confirmacao(self, envio):
        from .lembretes import gerar_lembretes

        with transaction.atomic():
            self.assertEqual(gerar_lembretes(agora=self.agora), 1)
            self.assertEqual(Notificacao.objects.count(), 1)
            envio.assert_not_called()
        envio.assert_called_once_with(self.aluno)

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_rollback_descarta_lembretes_e_push(self, envio):
        from .lembretes import gerar_lembretes

        with self.assertRaisesRegex(RuntimeError, "Rollback simulado"):
            with transaction.atomic():
                gerar_lembretes(agora=self.agora)
                raise RuntimeError("Rollback simulado")
        self.assertFalse(Notificacao.objects.exists())
        envio.assert_not_called()

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    def test_falha_push_preserva_avisos_e_demais_envios(self, envio):
        from .lembretes import gerar_lembretes

        outro = Usuario.objects.create_user(username="outro_transacao", tipo="ALUNO")
        self.disciplina.alunos.add(outro)
        envio.side_effect = [RuntimeError("Falha simulada"), {"enviadas": 1, "falhas": 0}]
        with self.assertLogs("django.db.backends.base", level="ERROR"):
            self.assertEqual(gerar_lembretes(agora=self.agora), 2)
        self.assertEqual(Notificacao.objects.count(), 2)
        self.assertEqual(envio.call_count, 2)
        self.assertEqual(gerar_lembretes(agora=self.agora), 0)
        self.assertEqual(envio.call_count, 2)

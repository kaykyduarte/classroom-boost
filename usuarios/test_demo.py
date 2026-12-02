import ast
import hashlib
import os
import secrets
import sqlite3
import tempfile
from datetime import timedelta
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.models import Sum
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from atividades.models import Atividade, ConclusaoAtividade, Disciplina
from chat.models import Conversa, Mensagem
from config.demo_segredos import preparar_segredo, preparar_vapid
from config.demo_utils import validar_banco_demo
from demo.gerar_pacote import copiar_banco_demo, proteger_manage_demo, remover_chave_desenvolvimento
from gamificacao.models import EventoXP, Progresso
from gamificacao.services import obter_conquistas
from notificacoes.models import Notificacao, PushSubscription


@override_settings(DEMO_MODE=True, SETTINGS_MODULE="config.settings_demo")
class PopularDemoTests(TestCase):
    def popular(self, *args):
        saida = StringIO()
        call_command("popular_demo", *args, stdout=saida)
        return saida.getvalue()

    def test_recusa_configuracao_padrao_antes_de_consultar_banco(self):
        with override_settings(DEMO_MODE=False, SETTINGS_MODULE="config.settings"), self.assertNumQueries(0):
            with self.assertRaises(CommandError):
                self.popular()
        self.assertFalse(get_user_model().objects.exists())

    def test_recusa_flag_demo_com_modulo_de_desenvolvimento(self):
        with override_settings(SETTINGS_MODULE="config.settings"), self.assertNumQueries(0):
            with self.assertRaises(CommandError):
                self.popular()

    def test_recusa_nome_de_banco_de_desenvolvimento(self):
        with patch.dict(connection.settings_dict, {"NAME": str(settings.BASE_DIR / "db.sqlite3")}):
            with self.assertRaises(CommandError):
                validar_banco_demo()

    def test_recusa_link_do_banco_demo_para_banco_de_desenvolvimento(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            banco = raiz / "db.sqlite3"
            banco.write_bytes(b"registro que deve ser preservado")
            os.link(banco, raiz / "db_demo.sqlite3")
            with override_settings(BASE_DIR=raiz), patch.dict(connection.settings_dict, {"NAME": str(raiz / "db_demo.sqlite3")}):
                with self.assertRaises(CommandError):
                    validar_banco_demo()

    def test_cria_cenarios_ficticios_sem_inscricoes_push(self):
        self.popular()
        self.assertEqual(get_user_model().objects.filter(tipo="PROFESSOR").count(), 3)
        self.assertEqual(get_user_model().objects.filter(tipo="ALUNO").count(), 12)
        for modelo, total in ((Disciplina, 4), (Atividade, 20), (Notificacao, 126),
                              (ConclusaoAtividade, 18), (Conversa, 6), (Mensagem, 18)):
            self.assertEqual(modelo.objects.count(), total)
        self.assertFalse(PushSubscription.objects.exists())
        self.assertTrue(all(not u.has_usable_password() for u in get_user_model().objects.all()))
        self.assertIn("example.invalid", get_user_model().objects.first().email)

    def test_idempotencia_preserva_todos_registros_e_datas(self):
        self.popular()
        modelos = (get_user_model(), Disciplina, Atividade, Notificacao, ConclusaoAtividade,
                   Conversa, Mensagem, Progresso, EventoXP)
        antes = {modelo: list(modelo.objects.order_by("pk").values()) for modelo in modelos}
        saida = self.popular()
        for modelo in modelos:
            self.assertEqual(list(modelo.objects.order_by("pk").values()), antes[modelo])
        self.assertIn("atividades: 0", saida)
        self.assertIn("eventos_xp: 0", saida)

    def test_preserva_senha_definida_pelo_operador(self):
        self.popular()
        aluno = get_user_model().objects.get(username="aluno_demo")
        aluno.set_password(secrets.token_urlsafe(24))
        aluno.save(update_fields=["password"])
        anterior = aluno.password
        self.popular()
        aluno.refresh_from_db()
        self.assertEqual(aluno.password, anterior)

    def test_colisao_com_conta_existente_reverte_toda_transacao(self):
        existente = get_user_model().objects.create_user(username="aluno_demo", tipo="ALUNO")
        with self.assertRaises(CommandError):
            self.popular()
        self.assertEqual(list(get_user_model().objects.values_list("pk", flat=True)), [existente.pk])
        self.assertFalse(Disciplina.objects.exists())

    def test_preserva_registros_manuais_em_disciplina_demo(self):
        self.popular()
        manual = Atividade.objects.create(
            titulo="Criada manualmente", descricao="Não pertence ao catálogo",
            disciplina=Disciplina.objects.first(), prazo=timezone.now() + timedelta(days=9),
        )
        antes = manual.prazo
        self.popular("--atualizar-prazos")
        manual.refresh_from_db()
        self.assertEqual(manual.prazo, antes)
        self.assertEqual(Atividade.objects.count(), 21)

    def test_atualizacao_de_prazos_e_explicita_e_preserva_historico(self):
        self.popular()
        anterior = {a.pk: a.prazo for a in Atividade.objects.all()}
        eventos = list(EventoXP.objects.order_by("pk").values())
        with patch("usuarios.management.commands.popular_demo.timezone.now", return_value=timezone.now() + timedelta(days=2)):
            self.popular()
            self.assertEqual({a.pk: a.prazo for a in Atividade.objects.all()}, anterior)
            saida = self.popular("--atualizar-prazos")
        self.assertIn("prazos_atualizados: 20", saida)
        self.assertTrue(all(a.prazo > anterior[a.pk] for a in Atividade.objects.all()))
        self.assertEqual(Notificacao.objects.count(), 126)
        self.assertEqual(list(EventoXP.objects.order_by("pk").values()), eventos)

    def test_xp_corresponde_a_eventos_de_notificacoes_importantes_visualizadas(self):
        self.popular()
        for progresso in Progresso.objects.all():
            self.assertEqual(progresso.xp_total, progresso.eventos_xp.aggregate(total=Sum("quantidade"))["total"])
        for evento in EventoXP.objects.select_related("progresso"):
            aviso = Notificacao.objects.get(pk=evento.referencia_id)
            self.assertEqual(aviso.destinatario_id, evento.progresso.aluno_id)
            self.assertTrue(aviso.visualizada)
            self.assertEqual(aviso.tipo, Notificacao.Tipo.NOVA_ATIVIDADE)
            self.assertIn(aviso.prioridade, (Notificacao.Prioridade.IMPORTANTE, Notificacao.Prioridade.URGENTE))
            self.assertEqual(evento.quantidade, 10)

    def test_integridade_das_matriculas_conclusoes_e_conversas(self):
        self.popular()
        for conclusao in ConclusaoAtividade.objects.select_related("atividade"):
            self.assertTrue(conclusao.atividade.disciplina.alunos.filter(pk=conclusao.aluno_id).exists())
        for conversa in Conversa.objects.select_related("disciplina"):
            self.assertEqual(conversa.professor_id, conversa.disciplina.professor_id)
            self.assertTrue(conversa.disciplina.alunos.filter(pk=conversa.aluno_id).exists())
            self.assertFalse(conversa.mensagens.exclude(remetente_id__in=[conversa.aluno_id, conversa.professor_id]).exists())

    @patch("notificacoes.push_services.enviar_push_para_usuario")
    @patch("requests.sessions.Session.request", side_effect=AssertionError("HTTP proibido"))
    def test_populacao_nao_agenda_push_nem_http(self, http, envio):
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.popular()
        self.assertEqual(callbacks, [])
        http.assert_not_called()
        envio.assert_not_called()

    def test_aluno_principal_esta_proximo_do_proximo_nivel_e_novo_comeca_zero(self):
        self.popular()
        aluno = get_user_model().objects.get(username="aluno_demo")
        conquistas = obter_conquistas(aluno)
        self.assertEqual(conquistas["nivel"]["xp_total"], 40)
        self.assertEqual(conquistas["nivel"]["xp_restante"], 10)
        self.assertGreater(conquistas["conquistas_total"], 0)
        self.assertLess(conquistas["conquistas_total"], 6)
        novo = get_user_model().objects.get(username="aluno_novo")
        self.assertEqual(obter_conquistas(novo)["conquistas_total"], 0)
        self.assertFalse(Progresso.objects.filter(aluno=novo).exists())
        dedicado = get_user_model().objects.get(username="aluno_dedicado")
        self.assertEqual(obter_conquistas(dedicado)["nivel"]["nome"], "Dedicado")

    def test_dashboards_conquistas_e_ranking_com_dados_reais(self):
        self.popular()
        aluno = get_user_model().objects.get(username="aluno_demo")
        self.client.force_login(aluno)
        resposta = self.client.get(reverse("usuarios:painel"))
        self.assertEqual(resposta.status_code, 200)
        self.assertGreater(resposta.context["taxa_conclusao"], 0)
        self.assertLess(resposta.context["taxa_conclusao"], 100)
        self.assertEqual(self.client.get(reverse("gamificacao:conquistas")).status_code, 200)
        self.assertEqual(self.client.get(reverse("gamificacao:ranking")).status_code, 200)
        self.client.force_login(get_user_model().objects.get(username="professor_demo"))
        contexto = self.client.get(reverse("usuarios:painel")).context
        for campo in ("taxa_conclusao", "taxa_visualizacao"):
            self.assertGreater(contexto[campo], 0)
            self.assertLess(contexto[campo], 100)

    def test_lembretes_internos_tem_cenarios_pendentes_e_nao_duplicam(self):
        self.popular()
        saida = StringIO()
        call_command("gerar_lembretes", "--sem-push", stdout=saida)
        quantidade = Notificacao.objects.count()
        self.assertGreater(quantidade, 126)
        call_command("gerar_lembretes", "--sem-push", stdout=StringIO())
        self.assertEqual(Notificacao.objects.count(), quantidade)
        avisos = Notificacao.objects.filter(tipo__in=[Notificacao.Tipo.LEMBRETE_24H, Notificacao.Tipo.LEMBRETE_48H]).exclude(titulo="Lembrete fictício já consultado")
        self.assertFalse(avisos.filter(atividade__prazo__lte=timezone.now()).exists())

    def test_contas_demo_preservam_restricoes_de_autorizacao(self):
        self.popular()
        aluno = get_user_model().objects.get(username="aluno_novo")
        self.client.force_login(aluno)
        conversa = Conversa.objects.exclude(aluno=aluno).first()
        self.assertEqual(self.client.get(reverse("chat:historico_conversa", kwargs={"conversa_id": conversa.pk})).status_code, 403)
        self.client.force_login(get_user_model().objects.get(username="professor_demo"))
        self.assertEqual(self.client.get(reverse("gamificacao:conquistas")).status_code, 403)


class SegredosExportacaoDemoTests(SimpleTestCase):
    def test_manage_portatil_recusa_configuracao_nao_explicita(self):
        fonte = proteger_manage_demo("import os\nimport sys\n")
        with patch("sys.argv", ["manage.py", "migrate"]), patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SystemExit, "Nenhum banco foi aberto"):
                exec(compile(fonte, "manage_demo", "exec"), {"__name__": "__main__"})

    def test_manage_portatil_aceita_apenas_configuracao_demo(self):
        fonte = proteger_manage_demo("import os\nimport sys\n")
        with patch("sys.argv", ["manage.py", "check", "--settings=config.settings_demo"]):
            exec(compile(fonte, "manage_demo", "exec"), {"__name__": "__main__"})

    def test_segredo_local_nao_e_substituido(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = preparar_segredo(Path(pasta))
            antes = caminho.read_bytes()
            preparar_segredo(Path(pasta))
            self.assertEqual(caminho.read_bytes(), antes)
            self.assertGreater(len(antes), 40)

    def test_vapid_novo_nao_sobrescreve_chaves_anteriores(self):
        with tempfile.TemporaryDirectory() as pasta:
            chave, env = preparar_vapid(Path(pasta), "mailto:operador@example.invalid")
            antes = chave.read_bytes()
            self.assertTrue(env.is_file())
            with self.assertRaises(FileExistsError):
                preparar_vapid(Path(pasta), "mailto:operador@example.invalid")
            self.assertEqual(chave.read_bytes(), antes)

    def test_vapid_recusa_contato_com_injecao_de_variavel(self):
        with tempfile.TemporaryDirectory() as pasta:
            with self.assertRaises(ValueError):
                preparar_vapid(Path(pasta), "mailto:a@example.invalid\nOUTRA=valor")

    def test_exportacao_remove_chave_literal_sem_alterar_fonte_original(self):
        valor = secrets.token_urlsafe(24)
        fonte = f'import os\nSECRET_KEY = {valor!r}\nDEBUG = True\n'
        exportada = remover_chave_desenvolvimento(fonte)
        self.assertNotIn(valor, exportada)
        self.assertIn(valor, fonte)
        ast.parse(exportada)

    def test_copia_sqlite_preserva_origem_e_remove_dados_push_e_sessoes(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta); origem = raiz / "db_demo.sqlite3"; destino = raiz / "exportado.sqlite3"
            with closing(sqlite3.connect(origem)) as banco:
                banco.executescript("CREATE TABLE usuarios_usuario(id INTEGER); INSERT INTO usuarios_usuario VALUES(1); CREATE TABLE notificacoes_pushsubscription(id INTEGER); INSERT INTO notificacoes_pushsubscription VALUES(1); CREATE TABLE django_session(id INTEGER); INSERT INTO django_session VALUES(1);")
            antes = hashlib.sha256(origem.read_bytes()).hexdigest()
            copiar_banco_demo(origem, destino)
            self.assertEqual(hashlib.sha256(origem.read_bytes()).hexdigest(), antes)
            with closing(sqlite3.connect(destino)) as banco:
                self.assertEqual(banco.execute("SELECT COUNT(*) FROM usuarios_usuario").fetchone()[0], 1)
                self.assertEqual(banco.execute("SELECT COUNT(*) FROM notificacoes_pushsubscription").fetchone()[0], 0)
                self.assertEqual(banco.execute("SELECT COUNT(*) FROM django_session").fetchone()[0], 0)

    def test_exportacao_recusa_banco_em_escrita(self):
        with tempfile.TemporaryDirectory() as pasta:
            origem = Path(pasta) / "db_demo.sqlite3"
            with closing(sqlite3.connect(origem)) as banco:
                banco.execute("CREATE TABLE teste(id INTEGER)")
                banco.execute("BEGIN IMMEDIATE")
                with self.assertRaisesRegex(ValueError, "Banco em escrita"):
                    copiar_banco_demo(origem, Path(pasta) / "copia.sqlite3")

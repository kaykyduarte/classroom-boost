from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from atividades.models import Atividade, ConclusaoAtividade, Disciplina
from notificacoes.models import Notificacao

from .configuracao import MEDALHAS, NIVEIS
from .models import EventoXP, Progresso
from .progressao import calcular_medalhas, calcular_nivel
from .services import conceder_xp, obter_conquistas
from .views import ranking


class CalculoNiveisTests(SimpleTestCase):
    def test_limites_dos_cinco_niveis(self):
        for xp, esperado in [(0, 1), (49, 1), (50, 2), (149, 2), (150, 3),
                             (299, 3), (300, 4), (499, 4), (500, 5)]:
            with self.subTest(xp=xp):
                nivel = calcular_nivel(xp)
                self.assertEqual(nivel["numero"], esperado)
                self.assertEqual(nivel["nome"], NIVEIS[esperado - 1]["nome"])
                self.assertEqual(nivel["icone"], NIVEIS[esperado - 1]["icone"])
                self.assertEqual(nivel["xp_total"], xp)

    def test_progresso_no_intervalo_do_nivel_aprendiz(self):
        nivel = calcular_nivel(120)
        self.assertEqual(nivel["nome"], "Aprendiz")
        self.assertEqual(nivel["percentual_progresso"], 70)
        self.assertEqual(nivel["xp_minimo"], 50)
        self.assertEqual(nivel["xp_proximo_nivel"], 150)
        self.assertEqual(nivel["xp_intervalo"], 100)
        self.assertEqual(nivel["xp_restante"], 30)
        self.assertEqual(nivel["proximo_nivel"]["nome"], "Dedicado")
        self.assertFalse(nivel["maximo"])

    def test_inicio_de_nivel_reinicia_percentual(self):
        for xp in (0, 50, 150, 300):
            with self.subTest(xp=xp):
                self.assertEqual(calcular_nivel(xp)["percentual_progresso"], 0)

    def test_percentuais_fracionarios_e_xp_restante(self):
        for xp, esperado in [(49, 98), (149, 99), (299, 99.3), (499, 99.5)]:
            with self.subTest(xp=xp):
                nivel = calcular_nivel(xp)
                self.assertEqual(nivel["percentual_progresso"], esperado)
                self.assertEqual(nivel["xp_restante"], 1)

    def test_nivel_maximo_em_500_xp_e_acima(self):
        for xp in (500, 501, 1500):
            with self.subTest(xp=xp):
                nivel = calcular_nivel(xp)
                self.assertTrue(nivel["maximo"])
                self.assertEqual(nivel["nome"], "Mestre")
                self.assertEqual(nivel["percentual_progresso"], 100)
                self.assertEqual(nivel["xp_total"], xp)
                self.assertEqual(nivel["xp_restante"], 0)
                self.assertIsNone(nivel["proximo_nivel"])
                self.assertIsNone(nivel["xp_proximo_nivel"])

    def test_resultado_nao_altera_catalogo(self):
        nivel = calcular_nivel(50)
        nivel["nome"] = "Alterado"
        nivel["proximo_nivel"]["nome"] = "Outro"
        self.assertEqual(calcular_nivel(50)["nome"], "Aprendiz")
        self.assertEqual(calcular_nivel(50)["proximo_nivel"]["nome"], "Dedicado")


class CalculoMedalhasTests(SimpleTestCase):
    def test_catalogo_tem_seis_identificadores_unicos(self):
        self.assertEqual({medalha["codigo"] for medalha in MEDALHAS}, {
            "primeiro_passo", "sempre_atento", "missao_cumprida",
            "estudante_dedicado", "em_evolucao", "aluno_destaque",
        })
        self.assertEqual(len(MEDALHAS), 6)

    def test_sem_indicadores_todas_medalhas_estao_bloqueadas(self):
        medalhas = calcular_medalhas({})
        self.assertEqual(len(medalhas), 6)
        for medalha in medalhas:
            self.assertFalse(medalha["conquistada"])
            self.assertEqual(medalha["progresso_atual"], 0)
            self.assertEqual(medalha["percentual_progresso"], 0)

    def test_limites_exatos_de_cada_medalha(self):
        for configuracao in MEDALHAS:
            for diferenca in (-1, 0, 1):
                with self.subTest(codigo=configuracao["codigo"], diferenca=diferenca):
                    atual = configuracao["meta"] + diferenca
                    medalhas = calcular_medalhas({configuracao["indicador"]: atual})
                    medalha = next(m for m in medalhas if m["codigo"] == configuracao["codigo"])
                    self.assertEqual(medalha["conquistada"], diferenca >= 0)
                    self.assertEqual(medalha["progresso_atual"], atual)

    def test_percentuais_intermediarios(self):
        medalhas = {m["codigo"]: m for m in calcular_medalhas({
            "notificacoes_visualizadas": 3, "atividades_concluidas": 2, "xp_total": 50,
        })}
        self.assertEqual(medalhas["sempre_atento"]["percentual_progresso"], 30)
        self.assertEqual(medalhas["estudante_dedicado"]["percentual_progresso"], 40)
        self.assertEqual(medalhas["em_evolucao"]["percentual_progresso"], 50)

    def test_metas_superadas_limitam_barra_sem_perder_progresso_real(self):
        medalhas = calcular_medalhas({
            "notificacoes_visualizadas": 30, "atividades_concluidas": 20, "xp_total": 1000,
        })
        self.assertTrue(all(m["conquistada"] for m in medalhas))
        for medalha in medalhas:
            self.assertEqual(medalha["percentual_progresso"], 100)
            self.assertEqual(medalha["progresso_limitado"], medalha["meta"])
        self.assertEqual(medalhas[0]["progresso_atual"], 30)


class DadosConquistasMixin:
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.aluno = Usuario.objects.create_user(username="aluno_conquistas", tipo=Usuario.Tipo.ALUNO)
        cls.outro = Usuario.objects.create_user(username="outro_conquistas", tipo=Usuario.Tipo.ALUNO)
        cls.professor = Usuario.objects.create_user(username="prof_conquistas", tipo=Usuario.Tipo.PROFESSOR)
        cls.disciplina = Disciplina.objects.create(nome="Conquistas", professor=cls.professor)
        cls.disciplina.alunos.add(cls.aluno, cls.outro)

    def criar_historico(self, aluno, notificacoes=0, conclusoes=0, visualizadas=True):
        atividades = Atividade.objects.bulk_create([
            Atividade(titulo=f"Tarefa {i}", disciplina=self.disciplina,
                      prazo=timezone.now() + timedelta(days=3))
            for i in range(max(notificacoes, conclusoes))
        ])
        Notificacao.objects.bulk_create([
            Notificacao(destinatario=aluno, atividade=atividade,
                        tipo=Notificacao.Tipo.LEMBRETE_24H, titulo="Lembrete", mensagem="Prazo",
                        visualizada=visualizadas,
                        visualizada_em=timezone.now() if visualizadas else None)
            for atividade in atividades[:notificacoes]
        ])
        ConclusaoAtividade.objects.bulk_create([
            ConclusaoAtividade(aluno=aluno, atividade=atividade)
            for atividade in atividades[:conclusoes]
        ])


class ConquistasServiceTests(DadosConquistasMixin, TestCase):
    def test_aluno_sem_progresso_comeca_do_zero_sem_criar_registros(self):
        conquistas = obter_conquistas(self.aluno)
        self.assertEqual(conquistas["nivel"]["xp_total"], 0)
        self.assertEqual(conquistas["nivel"]["nome"], "Iniciante")
        self.assertEqual(conquistas["conquistas_total"], 0)
        self.assertEqual(conquistas["medalhas_total"], 6)
        self.assertFalse(Progresso.objects.exists())
        self.assertFalse(EventoXP.objects.exists())

    def test_indicadores_reais_desbloqueiam_as_seis_medalhas(self):
        self.criar_historico(self.aluno, notificacoes=10, conclusoes=5)
        Progresso.objects.create(aluno=self.aluno, xp_total=500)
        conquistas = obter_conquistas(self.aluno)
        self.assertEqual(conquistas["conquistas_total"], 6)
        self.assertTrue(all(m["conquistada"] for m in conquistas["medalhas"]))

    def test_notificacoes_nao_visualizadas_nao_contam(self):
        self.criar_historico(self.aluno, notificacoes=10, visualizadas=False)
        conquistas = obter_conquistas(self.aluno)
        self.assertEqual(conquistas["conquistas_total"], 0)
        self.assertEqual(conquistas["medalhas"][0]["progresso_atual"], 0)

    def test_lembretes_visualizados_contam_para_medalhas_sem_conceder_xp(self):
        self.criar_historico(self.aluno, notificacoes=1, conclusoes=1)
        conquistas = obter_conquistas(self.aluno)
        self.assertEqual(conquistas["conquistas_total"], 2)
        self.assertFalse(Progresso.objects.exists())
        self.assertFalse(EventoXP.objects.exists())

    def test_dados_de_outro_aluno_nao_influenciam_conquistas(self):
        self.criar_historico(self.outro, notificacoes=10, conclusoes=5)
        Progresso.objects.create(aluno=self.outro, xp_total=500)
        conquistas = obter_conquistas(self.aluno)
        self.assertEqual(conquistas["nivel"]["xp_total"], 0)
        self.assertEqual(conquistas["conquistas_total"], 0)

    def test_historico_e_preservado_apos_remocao_da_matricula(self):
        self.criar_historico(self.aluno, notificacoes=1, conclusoes=1)
        self.disciplina.alunos.remove(self.aluno)
        self.assertEqual(obter_conquistas(self.aluno)["conquistas_total"], 2)

    def test_consulta_nao_modifica_xp_eventos_ou_datas(self):
        conceder_xp(aluno=self.aluno, codigo=EventoXP.Codigo.NOTIFICACAO_IMPORTANTE_VISUALIZADA,
                    referencia_id=1, quantidade=120)
        antes = list(Progresso.objects.values())
        eventos = list(EventoXP.objects.values())
        with CaptureQueriesContext(connection) as consultas:
            obter_conquistas(self.aluno)
            obter_conquistas(self.aluno)
        self.assertTrue(all(c["sql"].lstrip().upper().startswith("SELECT") for c in consultas))
        self.assertEqual(list(Progresso.objects.values()), antes)
        self.assertEqual(list(EventoXP.objects.values()), eventos)

    def test_quantidade_de_consultas_e_constante_para_todas_medalhas(self):
        with self.assertNumQueries(3):
            obter_conquistas(self.aluno)
        self.criar_historico(self.aluno, notificacoes=10, conclusoes=5)
        with self.assertNumQueries(3):
            obter_conquistas(self.aluno)

    def test_servico_rejeita_professor_e_usuario_nao_salvo(self):
        for usuario in (self.professor, get_user_model()(tipo="ALUNO")):
            with self.subTest(usuario=usuario), self.assertNumQueries(0):
                with self.assertRaises(ValidationError):
                    obter_conquistas(usuario)

    def test_visao_geral_identifica_apenas_um_nivel_atual(self):
        Progresso.objects.create(aluno=self.aluno, xp_total=120)
        niveis = obter_conquistas(self.aluno)["niveis"]
        self.assertEqual(len(niveis), 5)
        self.assertEqual([n["numero"] for n in niveis if n["atual"]], [2])
        self.assertEqual([n["numero"] for n in niveis if n["alcancado"]], [1, 2])


class ConquistasViewTests(DadosConquistasMixin, TestCase):
    def setUp(self):
        self.url = reverse("gamificacao:conquistas")

    def test_aluno_autenticado_visualiza_pagina_completa(self):
        self.client.force_login(self.aluno)
        resposta = self.client.get(self.url)
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, "gamificacao/conquistas.html")
        self.assertContains(resposta, "Minhas conquistas")
        self.assertContains(resposta, "Bloqueada", count=6)
        for medalha in MEDALHAS:
            self.assertContains(resposta, medalha["nome"])
        for nivel in NIVEIS:
            self.assertContains(resposta, nivel["nome"])

    def test_usuario_nao_autenticado_e_redirecionado(self):
        resposta = self.client.get(self.url)
        self.assertRedirects(resposta, f"{reverse('usuarios:login')}?next={self.url}")

    def test_professor_e_administrador_sem_perfil_aluno_recebem_403(self):
        admin = get_user_model().objects.create_superuser(username="admin_conquistas")
        self.professor.is_staff = True
        self.professor.save(update_fields=["is_staff"])
        for usuario in (self.professor, admin):
            with self.subTest(usuario=usuario):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_pagina_aceita_get_e_head_mas_rejeita_post(self):
        self.client.force_login(self.aluno)
        self.assertEqual(self.client.head(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertFalse(Progresso.objects.exists())

    def test_parametro_de_outro_aluno_e_ignorado(self):
        self.criar_historico(self.outro, notificacoes=10, conclusoes=5)
        Progresso.objects.create(aluno=self.outro, xp_total=500)
        self.client.force_login(self.aluno)
        resposta = self.client.get(self.url, {"aluno_id": self.outro.pk, "usuario_id": self.outro.pk})
        self.assertEqual(resposta.context["nivel"]["xp_total"], 0)
        self.assertEqual(resposta.context["conquistas_total"], 0)
        self.assertContains(resposta, "Bloqueada", count=6)

    def test_pagina_renderiza_medalhas_desbloqueadas_e_nivel_maximo(self):
        self.criar_historico(self.aluno, notificacoes=10, conclusoes=5)
        Progresso.objects.create(aluno=self.aluno, xp_total=500)
        self.client.force_login(self.aluno)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, "✓ Conquistada", count=6)
        self.assertContains(resposta, "Nível máximo alcançado!")
        self.assertContains(resposta, "500 <small>XP</small>", html=True)

    def test_percentual_fracionario_renderiza_atributo_html_sem_virgula(self):
        Progresso.objects.create(aluno=self.aluno, xp_total=499)
        self.client.force_login(self.aluno)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'value="99.5"')
        self.assertNotContains(resposta, 'value="99,5"')

    def test_dashboard_preserva_progresso_academico_e_mostra_gamificacao(self):
        self.criar_historico(self.aluno, notificacoes=1, conclusoes=1)
        Progresso.objects.create(aluno=self.aluno, xp_total=120)
        self.client.force_login(self.aluno)
        resposta = self.client.get(reverse("usuarios:painel"))
        self.assertEqual(resposta.context["taxa_conclusao"], 100)
        self.assertEqual(resposta.context["concluidas_total"], 1)
        self.assertEqual(resposta.context["pontos"], 120)
        self.assertEqual(resposta.context["gamificacao"]["nivel"]["percentual_progresso"], 70)
        self.assertEqual(resposta.context["gamificacao"]["conquistas_total"], 3)
        self.assertContains(resposta, "Meu progresso autodeclarado")
        self.assertContains(resposta, "EVOLUÇÃO DE XP")
        self.assertContains(resposta, self.url)

    def test_dashboard_sem_dados_nao_cria_progresso(self):
        self.client.force_login(self.aluno)
        resposta = self.client.get(reverse("usuarios:painel"))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context["gamificacao"]["nivel"]["nome"], "Iniciante")
        self.assertEqual(resposta.context["gamificacao"]["conquistas_total"], 0)
        self.assertFalse(Progresso.objects.exists())

    def test_link_de_navegacao_visivel_somente_para_alunos(self):
        for usuario in (self.aluno, self.professor):
            with self.subTest(usuario=usuario):
                self.client.force_login(usuario)
                resposta = self.client.get(reverse("gamificacao:ranking"))
                if usuario == self.aluno:
                    self.assertContains(resposta, self.url)
                else:
                    self.assertNotContains(resposta, self.url)

    def test_visitas_nao_alteram_xp_nem_visualizam_notificacoes(self):
        self.criar_historico(self.aluno, notificacoes=1, visualizadas=False)
        conceder_xp(aluno=self.aluno, codigo=EventoXP.Codigo.NOTIFICACAO_IMPORTANTE_VISUALIZADA,
                    referencia_id=1, quantidade=120)
        progresso = list(Progresso.objects.values())
        eventos = list(EventoXP.objects.values())
        self.client.force_login(self.aluno)
        for url in (self.url, reverse("usuarios:painel"), reverse("gamificacao:ranking")):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(list(Progresso.objects.values()), progresso)
        self.assertEqual(list(EventoXP.objects.values()), eventos)
        self.assertFalse(Notificacao.objects.get().visualizada)


class RankingNiveisTests(DadosConquistasMixin, TestCase):
    def test_ranking_mostra_nivel_e_preserva_ordem_por_xp(self):
        Progresso.objects.create(aluno=self.outro, xp_total=500)
        Progresso.objects.create(aluno=self.aluno, xp_total=120)
        self.client.force_login(self.aluno)
        resposta = self.client.get(reverse("gamificacao:ranking"))
        self.assertEqual([aluno.pk for aluno in resposta.context["alunos"]],
                         [self.outro.pk, self.aluno.pk])
        self.assertContains(resposta, "Nível 5 · Mestre")
        self.assertContains(resposta, "Nível 2 · Aprendiz")

    def test_ranking_nao_consulta_indicadores_privados_nem_gera_n_mais_um(self):
        request = RequestFactory().get(reverse("gamificacao:ranking"))
        request.user = self.professor
        with self.assertNumQueries(1):
            self.assertEqual(ranking(request).status_code, 200)
        get_user_model().objects.bulk_create([
            get_user_model()(username=f"ranking_extra_{i}", tipo="ALUNO") for i in range(25)
        ])
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(ranking(request).status_code, 200)
        self.assertEqual(len(consultas), 1)
        self.assertNotIn("notificacoes_notificacao", consultas[0]["sql"])
        self.assertNotIn("atividades_conclusaoatividade", consultas[0]["sql"])

    def test_ranking_preserva_limite_desempate_e_filtro_de_ativos(self):
        Usuario = get_user_model()
        Usuario.objects.bulk_create([
            Usuario(username=f"extra_{i:02}", tipo=Usuario.Tipo.ALUNO) for i in range(25)
        ])
        self.outro.is_active = False
        self.outro.save(update_fields=["is_active"])
        self.client.force_login(self.professor)
        alunos = self.client.get(reverse("gamificacao:ranking")).context["alunos"]
        self.assertEqual(len(alunos), 20)
        self.assertNotIn(self.outro.pk, [aluno.pk for aluno in alunos])
        self.assertEqual([aluno.username for aluno in alunos], sorted(aluno.username for aluno in alunos))

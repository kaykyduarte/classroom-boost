from collections import Counter
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from atividades.models import Atividade, ConclusaoAtividade, Disciplina
from chat.services import criar_ou_obter_conversa, enviar_mensagem
from config.demo_catalogo import ALUNOS, CONVERSAS, DISCIPLINAS, GRUPO_DEMO, MARCADOR, PROFESSORES, TAREFAS
from config.demo_utils import validar_banco_demo
from gamificacao.models import EventoXP
from notificacoes.models import Notificacao
from notificacoes.services import criar_notificacoes_da_atividade, marcar_como_visualizado


class Command(BaseCommand):
    help = "Popula exclusivamente o banco demo, sem exclusões, redefinição de senhas ou push."

    def add_arguments(self, parser):
        parser.add_argument(
            "--atualizar-prazos", action="store_true",
            help="Atualiza explicitamente apenas os prazos das 20 atividades gerenciadas.",
        )

    def handle(self, *args, **options):
        validar_banco_demo()
        self.criados = Counter()
        agora = timezone.now()
        with transaction.atomic():
            grupo, _ = Group.objects.get_or_create(name=GRUPO_DEMO)
            professores = [self.usuario(grupo, login, nome, "PROFESSOR") for login, nome in PROFESSORES]
            alunos = [self.usuario(grupo, login, nome, "ALUNO") for login, nome, _, _ in ALUNOS]
            disciplinas = []
            atividades = []
            avisos = {aluno.pk: [] for aluno in alunos}
            eventos_antes = EventoXP.objects.count()

            for codigo, nome, indice_professor, matriculados in DISCIPLINAS:
                disciplina, criada = Disciplina.objects.get_or_create(
                    nome=f"[DEMO] {nome}", defaults={"professor": professores[indice_professor]},
                )
                if disciplina.professor_id != professores[indice_professor].pk:
                    raise CommandError("Disciplina reservada já existe com outro professor. Nada foi alterado.")
                self.criados["disciplinas"] += criada
                disciplinas.append(disciplina)
                for indice in matriculados:
                    if not disciplina.alunos.filter(pk=alunos[indice].pk).exists():
                        disciplina.alunos.add(alunos[indice])
                        self.criados["matriculas"] += 1

                for numero, titulo, horas in TAREFAS:
                    descricao = (
                        f"[{MARCADOR}:{codigo}-{numero}]\n"
                        "Dados fictícios para demonstração. Resolva os exercícios e discuta suas dúvidas. "
                        "A conclusão é autodeclarada e não representa entrega ou correção."
                    )
                    atividade, criada = Atividade.objects.get_or_create(
                        disciplina=disciplina, titulo=f"[DEMO {codigo}-{numero}] {titulo}",
                        defaults={"descricao": descricao, "prazo": agora + timedelta(hours=horas)},
                    )
                    if atividade.descricao != descricao:
                        raise CommandError("Atividade reservada sem marcador esperado. Nada foi alterado.")
                    self.criados["atividades"] += criada
                    if options["atualizar_prazos"] and not criada:
                        atividade.prazo = agora + timedelta(hours=horas)
                        atividade.save(update_fields=["prazo"])
                        self.criados["prazos_atualizados"] += 1
                    atividades.append(atividade)
                    # O serviço cria avisos internos; não agenda nem executa push.
                    for aviso, novo in criar_notificacoes_da_atividade(
                        atividade, alunos=[alunos[i] for i in matriculados],
                    ):
                        self.criados["notificacoes"] += novo
                        if aviso.destinatario_id in avisos:
                            avisos[aviso.destinatario_id].append((aviso, novo))

            for aluno, (_, _, leituras, conclusoes) in zip(alunos, ALUNOS):
                elegiveis = [(n, novo) for n, novo in avisos[aluno.pk] if n.prioridade in (
                    Notificacao.Prioridade.IMPORTANTE, Notificacao.Prioridade.URGENTE,
                )]
                selecionados = elegiveis[:leituras]
                if leituras:
                    selecionados += [(n, novo) for n, novo in avisos[aluno.pk]
                                     if n.prioridade == Notificacao.Prioridade.NORMAL][:1]
                for aviso, novo in selecionados:
                    # Nunca modifica uma notificação existente em uma nova execução.
                    if novo:
                        marcar_como_visualizado(aviso.pk, aluno)
                        self.criados["visualizacoes"] += 1
                if aluno == alunos[0]:
                    lembrete, novo = Notificacao.objects.get_or_create(
                        destinatario=aluno, atividade=atividades[1], tipo=Notificacao.Tipo.LEMBRETE_48H,
                        defaults={"titulo": "Lembrete fictício já consultado", "mensagem": "Revise os exercícios guiados.",
                                  "prioridade": Notificacao.Prioridade.IMPORTANTE},
                    )
                    self.criados["notificacoes"] += novo
                    if novo:
                        marcar_como_visualizado(lembrete.pk, aluno)
                matriculadas = [a for a in atividades if a.disciplina.alunos.filter(pk=aluno.pk).exists()]
                for atividade in matriculadas[:conclusoes]:
                    _, nova = ConclusaoAtividade.objects.get_or_create(aluno=aluno, atividade=atividade)
                    self.criados["conclusoes"] += nova

            for indice_aluno, indice_disciplina in CONVERSAS:
                disciplina = disciplinas[indice_disciplina]
                aluno = alunos[indice_aluno]
                existente = disciplina.conversas.filter(aluno=aluno, professor=disciplina.professor).exists()
                conversa = criar_ou_obter_conversa(aluno, disciplina.professor, disciplina)
                self.criados["conversas"] += not existente
                for remetente, conteudo in (
                    (aluno, "Olá, professor! Posso confirmar a orientação da atividade?"),
                    (disciplina.professor, "Olá! Revise os exemplos da aula e explique seu raciocínio na resolução."),
                    (aluno, "Obrigado! Vou revisar os exemplos e registrar minhas dúvidas."),
                ):
                    if not conversa.mensagens.filter(remetente=remetente, conteudo=conteudo).exists():
                        enviar_mensagem(conversa, remetente, conteudo)
                        self.criados["mensagens"] += 1

            self.criados["eventos_xp"] = EventoXP.objects.count() - eventos_antes

        self.stdout.write(self.style.SUCCESS("Demonstração preparada. Registros novos/atualizados:"))
        for nome in ("professores", "alunos", "disciplinas", "matriculas", "atividades", "notificacoes",
                     "conclusoes", "conversas", "mensagens", "eventos_xp", "prazos_atualizados"):
            self.stdout.write(f"{nome}: {self.criados[nome]}")
        self.stdout.write("Senhas existentes preservadas. Contas novas têm senha inutilizável; use changepassword.")
        if options["atualizar_prazos"]:
            self.stdout.write("Prazos fictícios reposicionados explicitamente; histórico e lembretes existentes preservados.")

    def usuario(self, grupo, login, nome, tipo):
        Usuario = get_user_model()
        usuario = Usuario.objects.filter(username=login).first()
        if usuario is not None:
            if (usuario.email != f"{login}@example.invalid" or usuario.tipo != tipo
                    or usuario.is_staff or usuario.is_superuser or not usuario.groups.filter(pk=grupo.pk).exists()):
                raise CommandError(f"Nome reservado {login} já pertence a outro registro. Nada foi alterado.")
            return usuario
        usuario = Usuario.objects.create_user(
            username=login, email=f"{login}@example.invalid", first_name=nome,
            last_name="Demo", tipo=tipo,
        )
        usuario.groups.add(grupo)
        self.criados["alunos" if tipo == "ALUNO" else "professores"] += 1
        return usuario

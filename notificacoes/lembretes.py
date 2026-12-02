from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from atividades.models import Atividade, ConclusaoAtividade
from usuarios.models import Usuario

from .models import Notificacao
from .push_services import agendar_push_das_notificacoes


def gerar_lembretes(agora=None, enviar_push=True):
    """Cria avisos nas janelas (24h, 48h] e (0h, 24h], sem repetições.

    Sem um instante explícito, revalida o prazo a cada atividade. O modo sem
    push cria avisos definitivos: execuções seguintes não reenviam os existentes.
    """
    referencia = timezone.now() if agora is None else agora
    candidatos = Atividade.objects.filter(
        prazo__gt=referencia,
        prazo__lte=referencia + timedelta(hours=48),
    ).values_list("pk", flat=True)
    total = 0

    for atividade_id in candidatos.iterator(chunk_size=100):
        with transaction.atomic():
            # Compartilhado com a conclusão; não reutiliza matrículas em cache.
            atividade = (
                Atividade.objects.select_for_update()
                .filter(pk=atividade_id)
                .first()
            )
            instante = timezone.now() if agora is None else agora
            if atividade is None or not (
                instante < atividade.prazo <= instante + timedelta(hours=48)
            ):
                continue

            urgente = atividade.prazo <= instante + timedelta(hours=24)
            tipo = (
                Notificacao.Tipo.LEMBRETE_24H if urgente
                else Notificacao.Tipo.LEMBRETE_48H
            )
            prioridade = (
                Notificacao.Prioridade.URGENTE if urgente
                else Notificacao.Prioridade.IMPORTANTE
            )
            horas = 24 if urgente else 48
            concluidos = ConclusaoAtividade.objects.filter(
                atividade=atividade,
            ).values("aluno_id")
            alunos = atividade.disciplina.alunos.filter(
                tipo=Usuario.Tipo.ALUNO,
                is_active=True,
            ).exclude(pk__in=concluidos)
            novas = []

            for aluno in alunos:
                aviso, criada = Notificacao.objects.get_or_create(
                    destinatario=aluno,
                    atividade=atividade,
                    tipo=tipo,
                    defaults={
                        "titulo": f"Lembrete de prazo: até {horas} horas",
                        "mensagem": (
                            f'A atividade "{atividade.titulo}" vence em até {horas} horas.'
                        ),
                        "prioridade": prioridade,
                    },
                )
                if criada:
                    novas.append((aviso, criada))

            total += len(novas)
            if enviar_push:
                # O serviço existente registra callbacks robustos de on_commit.
                agendar_push_das_notificacoes(novas)

    return total

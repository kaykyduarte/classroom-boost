from django.db.models import Count, Exists, OuterRef, Q

from atividades.models import ConclusaoAtividade, Disciplina
from notificacoes.models import Notificacao

from .models import Usuario


def percentual(parte, total):
    return round(100 * parte / total) if total else 0


def metricas_professor(professor, atividades):
    """Indicadores de matrículas atuais, restritos às atividades do professor."""
    atividades = atividades.filter(disciplina__professor=professor)
    total = sum(
        atividades.annotate(
            matriculados=Count(
                "disciplina__alunos",
                filter=Q(disciplina__alunos__tipo=Usuario.Tipo.ALUNO),
                distinct=True,
            ),
        ).values_list("matriculados", flat=True)
    )
    matricula_atual = Disciplina.objects.filter(
        pk=OuterRef("atividade__disciplina_id"),
        alunos=OuterRef("aluno_id"),
    )
    conclusoes = ConclusaoAtividade.objects.filter(
        atividade__in=atividades,
        aluno__tipo=Usuario.Tipo.ALUNO,
    ).filter(Exists(matricula_atual)).count()
    destinatario_atual = Disciplina.objects.filter(
        pk=OuterRef("atividade__disciplina_id"),
        alunos=OuterRef("destinatario_id"),
    )
    avisos = Notificacao.objects.filter(
        atividade__in=atividades,
        destinatario__tipo=Usuario.Tipo.ALUNO,
        tipo=Notificacao.Tipo.NOVA_ATIVIDADE,
    ).filter(Exists(destinatario_atual))
    enviados = avisos.count()
    lidos = avisos.filter(visualizada=True).count()
    return {
        "conclusoes_total": conclusoes,
        "conclusoes_possiveis": total,
        "taxa_conclusao": percentual(conclusoes, total),
        "avisos_total": enviados,
        "avisos_lidos": lidos,
        "taxa_visualizacao": percentual(lidos, enviados),
    }

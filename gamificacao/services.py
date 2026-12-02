from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from atividades.models import ConclusaoAtividade
from notificacoes.models import Notificacao

from .configuracao import NIVEIS
from .models import EventoXP, Progresso
from .progressao import calcular_medalhas, calcular_nivel


def conceder_xp(*, aluno, codigo, referencia_id, quantidade):
    """Concede XP uma única vez para a combinação aluno + evento + origem.

    Retorna uma tupla (evento, criado):
    - criado=True: o evento foi registrado e o XP foi somado;
    - criado=False: esse evento já tinha sido registrado e nada foi somado.

    A função deve ser chamada pela camada de serviços, não diretamente por
    views ou signals que atualizem xp_total por conta própria.
    """

    if getattr(aluno, "pk", None) is None:
        raise ValidationError("O aluno precisa estar salvo no banco de dados.")

    if getattr(aluno, "tipo", None) != "ALUNO":
        raise ValidationError("Somente usuários do tipo ALUNO podem receber XP.")

    if codigo not in EventoXP.Codigo.values:
        raise ValidationError({"codigo": "Código de evento de XP inválido."})

    if isinstance(referencia_id, bool) or not isinstance(referencia_id, int) or referencia_id <= 0:
        raise ValidationError({"referencia_id": "A referência deve ser um ID inteiro positivo."})

    if isinstance(quantidade, bool) or not isinstance(quantidade, int) or quantidade <= 0:
        raise ValidationError({"quantidade": "A quantidade de XP deve ser um inteiro positivo."})

    with transaction.atomic():
        progresso, _ = Progresso.objects.get_or_create(aluno=aluno)

        # A restrição UniqueConstraint no banco torna esta operação idempotente,
        # inclusive quando duas requisições tentam registrar a mesma recompensa.
        evento, criado = EventoXP.objects.get_or_create(
            progresso=progresso,
            codigo=codigo,
            referencia_id=referencia_id,
            defaults={"quantidade": quantidade},
        )

        if criado:
            Progresso.objects.filter(pk=progresso.pk).update(
                xp_total=F("xp_total") + quantidade,
                atualizado_em=timezone.now(),
            )
            progresso.refresh_from_db(fields=["xp_total", "atualizado_em"])

        return evento, criado


def _consultar_indicadores(aluno):
    """Três consultas para todas as medalhas, considerando o histórico do aluno."""
    return {
        "xp_total": (
            Progresso.objects.filter(aluno=aluno)
            .values_list("xp_total", flat=True).first() or 0
        ),
        "notificacoes_visualizadas": Notificacao.objects.filter(
            destinatario=aluno, visualizada=True,
        ).count(),
        "atividades_concluidas": ConclusaoAtividade.objects.filter(aluno=aluno).count(),
    }


def obter_conquistas(aluno):
    """Consulta conquistas individuais sem criar registros ou conceder XP."""
    if not getattr(aluno, "pk", None) or getattr(aluno, "tipo", None) != "ALUNO":
        raise ValidationError("Somente alunos cadastrados podem consultar conquistas.")

    indicadores = _consultar_indicadores(aluno)
    nivel = calcular_nivel(indicadores["xp_total"])
    medalhas = calcular_medalhas(indicadores)
    return {
        "nivel": nivel,
        "medalhas": medalhas,
        "conquistas_total": sum(medalha["conquistada"] for medalha in medalhas),
        "medalhas_total": len(medalhas),
        "niveis": [
            {
                **configuracao,
                "atual": configuracao["numero"] == nivel["numero"],
                "alcancado": indicadores["xp_total"] >= configuracao["xp_minimo"],
            }
            for configuracao in NIVEIS
        ],
    }

"""Cálculos puros de progressão, sem acesso ou alteração do banco de dados."""

from .configuracao import MEDALHAS, NIVEIS


def calcular_nivel(xp_total):
    xp_total = max(0, xp_total)
    indice = max(i for i, nivel in enumerate(NIVEIS) if xp_total >= nivel["xp_minimo"])
    atual = NIVEIS[indice]
    maximo = indice == len(NIVEIS) - 1
    proximo = None if maximo else dict(NIVEIS[indice + 1])
    intervalo = 0 if maximo else proximo["xp_minimo"] - atual["xp_minimo"]
    percentual = (
        100 if maximo
        else round(100 * (xp_total - atual["xp_minimo"]) / intervalo, 1)
    )
    return {
        **atual,
        "xp_total": xp_total,
        "proximo_nivel": proximo,
        "xp_proximo_nivel": None if maximo else proximo["xp_minimo"],
        "xp_intervalo": intervalo,
        "xp_restante": 0 if maximo else proximo["xp_minimo"] - xp_total,
        "percentual_progresso": percentual,
        "maximo": maximo,
    }


def calcular_medalhas(indicadores):
    medalhas = []
    for configuracao in MEDALHAS:
        atual = max(0, indicadores.get(configuracao["indicador"], 0))
        meta = configuracao["meta"]
        medalhas.append({
            **configuracao,
            "progresso_atual": atual,
            "progresso_limitado": min(atual, meta),
            "percentual_progresso": round(100 * min(atual, meta) / meta, 1),
            "conquistada": atual >= meta,
        })
    return medalhas

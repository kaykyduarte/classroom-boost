"""Catálogo de níveis e medalhas do MVP; códigos identificam cada conquista."""

NIVEIS = (
    {"numero": 1, "nome": "Iniciante", "xp_minimo": 0, "icone": "🌱"},
    {"numero": 2, "nome": "Aprendiz", "xp_minimo": 50, "icone": "🥉"},
    {"numero": 3, "nome": "Dedicado", "xp_minimo": 150, "icone": "🥈"},
    {"numero": 4, "nome": "Especialista", "xp_minimo": 300, "icone": "🥇"},
    {"numero": 5, "nome": "Mestre", "xp_minimo": 500, "icone": "🏆"},
)

MEDALHAS = (
    {
        "codigo": "primeiro_passo", "nome": "Primeiro passo", "icone": "🔔",
        "descricao": "Visualize sua primeira notificação.",
        "indicador": "notificacoes_visualizadas", "meta": 1,
    },
    {
        "codigo": "sempre_atento", "nome": "Sempre atento", "icone": "⚡",
        "descricao": "Visualize 10 notificações.",
        "indicador": "notificacoes_visualizadas", "meta": 10,
    },
    {
        "codigo": "missao_cumprida", "nome": "Missão cumprida", "icone": "🎯",
        "descricao": "Registre a conclusão de sua primeira atividade.",
        "indicador": "atividades_concluidas", "meta": 1,
    },
    {
        "codigo": "estudante_dedicado", "nome": "Estudante dedicado", "icone": "📚",
        "descricao": "Registre a conclusão de 5 atividades.",
        "indicador": "atividades_concluidas", "meta": 5,
    },
    {
        "codigo": "em_evolucao", "nome": "Em evolução", "icone": "⭐",
        "descricao": "Acumule 100 XP em sua jornada.",
        "indicador": "xp_total", "meta": 100,
    },
    {
        "codigo": "aluno_destaque", "nome": "Aluno destaque", "icone": "🏆",
        "descricao": "Acumule 500 XP e alcance o nível Mestre.",
        "indicador": "xp_total", "meta": 500,
    },
)

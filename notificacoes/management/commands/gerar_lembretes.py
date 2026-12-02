from django.core.management.base import BaseCommand
from notificacoes.lembretes import gerar_lembretes


class Command(BaseCommand):
    help = "Gera lembretes de atividades pendentes com prazo em até 48 ou 24 horas."

    def add_arguments(self, parser):
        parser.add_argument("--sem-push", action="store_true", help="Cria apenas avisos internos.")

    def handle(self, *args, **options):
        total = gerar_lembretes(enviar_push=not options["sem_push"])
        self.stdout.write(self.style.SUCCESS(f"Lembretes criados: {total}"))

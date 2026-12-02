from django.conf import settings


def ambiente_demo(request):
    return {"ambiente_demo": getattr(settings, "DEMO_MODE", False)}

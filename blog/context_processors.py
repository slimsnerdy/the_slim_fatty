from django.conf import settings


def canonical(request):
    context = {
        'CANONICAL_PATH': request.build_absolute_uri(request.path),
    }
    return context


def app_version(request):
    return {
        'APP_VERSION': getattr(settings, 'APP_VERSION', ''),
    }
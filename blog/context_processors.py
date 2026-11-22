from django.conf import settings
from blog.models import Post


def canonical(request):
    context = {
        'CANONICAL_PATH': request.build_absolute_uri(request.path),
        'RECIPE_CATEGORIES': Post.CATEGORY_CHOICES,
    }
    return context


def app_version(request):
    return {
        'APP_VERSION': getattr(settings, 'APP_VERSION', ''),
    }

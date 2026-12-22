from django.conf import settings
from django.utils import timezone
from blog.models import Post


def canonical(request):
    context = {
        'CANONICAL_PATH': request.build_absolute_uri(request.path),
        'RECIPE_CATEGORIES': Post.CATEGORY_CHOICES,
    }
    return context


def get_seasonal_badge_path(today=None):
    date_val = today if today is not None else timezone.localdate()
    md = (date_val.month, date_val.day)
    if (3, 20) <= md <= (6, 20):
        return 'seasonal/spring_seedling.svg'
    if (6, 21) <= md <= (9, 21):
        return 'seasonal/summer_sun.svg'
    if (9, 22) <= md <= (12, 20):
        return 'seasonal/fall_maple_leaf.svg'
    return 'seasonal/winter_snowflake.svg'


def app_version(request):
    return {
        'APP_VERSION': getattr(settings, 'APP_VERSION', ''),
        'SEASONAL_BADGE_PATH': get_seasonal_badge_path(),
    }

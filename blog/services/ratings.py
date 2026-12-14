import hashlib

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Case, F, IntegerField, Value, When
from django.db.models.functions import Greatest

from blog.models import Post, PostRating

RATING_THROTTLE_LIMIT = 15
RATING_THROTTLE_WINDOW_SECONDS = 60


def get_client_ip_hash(request) -> str:
    """Return a salted SHA-256 hex digest of the client's IP address."""
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded_for:
        raw_ip = forwarded_for.split(",")[0].strip()
    else:
        raw_ip = (request.META.get("REMOTE_ADDR") or "").strip()

    salted = f"{settings.SECRET_KEY}:{raw_ip}".encode("utf-8")
    return hashlib.sha256(salted).hexdigest()


def is_rating_throttled(
    ip_hash: str,
    limit: int = RATING_THROTTLE_LIMIT,
    window_seconds: int = RATING_THROTTLE_WINDOW_SECONDS,
) -> bool:
    """Return True if this IP hash has exceeded the burst rating limit."""
    cache_key = f"donut_rate_limit:{ip_hash}"
    if cache.add(cache_key, 1, timeout=window_seconds):
        return False
    try:
        count = cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, 1, timeout=window_seconds)
        return False
    return count > limit


def record_post_rating(post: Post, ip_hash: str, rating: int) -> Post:
    """Atomically upsert a PostRating for (post, ip_hash) and update Post aggregates."""
    with transaction.atomic():
        existing = (
            PostRating.objects.select_for_update()
            .filter(post=post, ip_hash=ip_hash)
            .first()
        )

        if existing is None:
            try:
                with transaction.atomic():
                    PostRating.objects.create(
                        post=post,
                        ip_hash=ip_hash,
                        rating=rating,
                    )
                Post.objects.filter(pk=post.pk).update(
                    rating_sum=F("rating_sum") + rating,
                    rating_count=F("rating_count") + 1,
                )
            except IntegrityError:
                existing = (
                    PostRating.objects.select_for_update()
                    .get(post=post, ip_hash=ip_hash)
                )

        if existing is not None:
            delta = rating - existing.rating
            if delta != 0:
                existing.rating = rating
                existing.save(update_fields=["rating", "updated_at"])
                Post.objects.filter(pk=post.pk).update(
                    rating_sum=Case(
                        When(rating_count=0, then=Value(rating)),
                        default=Greatest(F("rating_sum") + delta, Value(0)),
                        output_field=IntegerField(),
                    ),
                    rating_count=Case(
                        When(rating_count=0, then=Value(1)),
                        default=F("rating_count"),
                        output_field=IntegerField(),
                    ),
                )

    post.refresh_from_db(fields=["rating_sum", "rating_count"])
    return post

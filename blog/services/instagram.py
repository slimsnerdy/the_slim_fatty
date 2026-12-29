from contextlib import contextmanager
import os
import requests
import logging
from django.db import connection
from django.utils import timezone

from blog.services.caption import generate_caption

logger = logging.getLogger(__name__)

GRAPH_API_VERSION = "v26.0"
BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
DEFAULT_S3_BASE = "https://the-slim-fatty-bucket.s3.us-west-1.amazonaws.com"
INSTAGRAM_CRON_LOCK_KEY = 73419001
INSTAGRAM_POST_LOCK_NAMESPACE = 73419002


@contextmanager
def pg_advisory_lock(key: int, secondary_key: int | None = None):
    """Non-blocking PostgreSQL session advisory lock; yields True if acquired."""
    if connection.vendor != "postgresql":
        yield True
        return

    acquired = False
    with connection.cursor() as cursor:
        if secondary_key is None:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        else:
            cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", [key, secondary_key])
        acquired = bool(cursor.fetchone()[0])

    try:
        yield acquired
    finally:
        if acquired and not connection.needs_rollback:
            with connection.cursor() as cursor:
                if secondary_key is None:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
                else:
                    cursor.execute(
                        "SELECT pg_advisory_unlock(%s, %s)", [key, secondary_key]
                    )


def _get_s3_base_url() -> str:
    bucket = os.environ.get("AWS_STORAGE_BUCKET_NAME")
    region = os.environ.get("AWS_S3_REGION_NAME")
    if bucket and region:
        return f"https://{bucket}.s3.{region}.amazonaws.com"
    return DEFAULT_S3_BASE


def resolve_post_image_urls(post) -> list[str]:
    """
    Resolves ordered, deduplicated public S3 image URLs for a Post:
    Hero image first, followed by PostImage gallery ordered by (order, id), capped at 10.
    """
    s3_base = _get_s3_base_url()
    image_urls = []

    hero_name = (post.image.name or "").strip() if post.image else ""
    if hero_name:
        image_urls.append(f"{s3_base}/{hero_name.lstrip('/')}")

    for gallery_item in post.postimage_set.all().order_by("order", "id"):
        gal_name = (gallery_item.image.name or "").strip() if gallery_item.image else ""
        if gal_name:
            url = f"{s3_base}/{gal_name.lstrip('/')}"
            if url not in image_urls:
                image_urls.append(url)

    return image_urls[:10]


def resolve_post_caption(post, *, fast_failover: bool = False) -> tuple[str, bool]:
    """
    Returns (caption_text, was_auto_generated).
    Uses post.instagram_caption as-is when non-empty; otherwise generates via caption.py.
    """
    existing = (post.instagram_caption or "").strip()
    if existing:
        return existing, False

    description = str(post.intro or post.meta_description or "")
    recipe_context = str(post.recipe or "")[:500]
    tags = list(post.tags.values_list("name", flat=True)) if post.pk else []
    caption = generate_caption(
        title=post.title,
        description=description,
        ingredients=recipe_context,
        tags=tags,
        fast_failover=fast_failover,
    )
    return caption, True


def publish_post_to_instagram(
    post,
    *,
    dry_run: bool = False,
    mark_published: bool = False,
    fast_failover: bool = False,
    source: str = "manual",
) -> dict:
    """
    Shared end-to-end Instagram publish pipeline for a Post:
    - Resolves ordered S3 slide URLs (single photo or carousel up to 10 slides)
    - Uses post.instagram_caption override or auto-generates via Gemini
    - Publishes via Meta Graph API (unless dry_run=True)
    - Only after Meta Graph API succeeds, persists instagram_posted_at,
      instagram_post_source, instagram_caption, and (when mark_published=True) status=1.
    """
    if source not in {"cron", "manual"}:
        raise ValueError(f"Invalid Instagram publish source: {source!r}")

    if not dry_run and post.pk:
        with pg_advisory_lock(INSTAGRAM_POST_LOCK_NAMESPACE, post.pk) as locked:
            if not locked:
                raise ValueError(
                    f"Post '{post.title}' is currently being published to Instagram."
                )
            return _publish_post_to_instagram_unlocked(
                post,
                dry_run=False,
                mark_published=mark_published,
                fast_failover=fast_failover,
                source=source,
            )

    return _publish_post_to_instagram_unlocked(
        post,
        dry_run=dry_run,
        mark_published=mark_published,
        fast_failover=fast_failover,
        source=source,
    )


def _publish_post_to_instagram_unlocked(
    post,
    *,
    dry_run: bool = False,
    mark_published: bool = False,
    fast_failover: bool = False,
    source: str = "manual",
) -> dict:
    if not dry_run:
        already_posted = post.instagram_posted_at is not None or (
            bool(post.pk)
            and type(post)
            .objects.filter(pk=post.pk, instagram_posted_at__isnull=False)
            .exists()
        )
        if already_posted:
            raise ValueError(f"Post '{post.title}' was already posted to Instagram.")

    image_urls = resolve_post_image_urls(post)
    if not image_urls:
        raise ValueError(f"Post '{post.title}' has no valid images.")

    caption, was_generated = resolve_post_caption(post, fast_failover=fast_failover)

    if dry_run:
        return {
            "id": None,
            "dry_run": True,
            "slides": len(image_urls),
            "image_urls": image_urls,
            "caption": caption,
            "caption_source": "auto-generated" if was_generated else "override",
        }

    if len(image_urls) > 1:
        result = publish_carousel_to_instagram(image_urls=image_urls, caption=caption)
    else:
        result = publish_photo_to_instagram(image_url=image_urls[0], caption=caption)

    if not result or not result.get("id"):
        raise RuntimeError("Instagram publish response missing media id.")

    now = timezone.now()
    update_fields = ["instagram_posted_at", "instagram_post_source"]
    post.instagram_posted_at = now
    post.instagram_post_source = source

    if was_generated or (post.instagram_caption or "").strip() != caption:
        post.instagram_caption = caption
        update_fields.append("instagram_caption")

    if mark_published and post.status != 1:
        post.status = 1
        update_fields.append("status")

    post.save(update_fields=update_fields)

    return {
        "id": result.get("id"),
        "dry_run": False,
        "slides": len(image_urls),
        "image_urls": image_urls,
        "caption": caption,
        "caption_source": "auto-generated" if was_generated else "override",
        "posted_at": now,
        "source": source,
    }


def publish_photo_to_instagram(image_url: str, caption: str) -> dict:
    """
    Publishes a single photo post to the @theslimfatty Instagram feed.
    Requires a publicly accessible image_url (e.g. S3).
    """
    user_id = os.environ.get("INSTAGRAM_USER_ID")
    access_token = os.environ.get("INSTAGRAM_ACCESS_TOKEN")

    if not user_id or not access_token:
        raise ValueError("Missing INSTAGRAM_USER_ID or INSTAGRAM_ACCESS_TOKEN in environment.")

    # 1. Create Media Container
    container_url = f"{BASE_URL}/{user_id}/media"
    container_payload = {
        "image_url": image_url,
        "caption": caption,
        "access_token": access_token,
    }

    resp = requests.post(container_url, data=container_payload, timeout=30)
    resp_data = resp.json()

    if resp.status_code != 200 or "id" not in resp_data:
        logger.error(f"Failed to create IG container: {resp_data}")
        raise RuntimeError(f"Instagram Container Creation Failed: {resp_data}")

    creation_id = resp_data["id"]

    # 2. Publish Container
    publish_url = f"{BASE_URL}/{user_id}/media_publish"
    publish_payload = {
        "creation_id": creation_id,
        "access_token": access_token,
    }

    pub_resp = requests.post(publish_url, data=publish_payload, timeout=30)
    pub_data = pub_resp.json()

    if pub_resp.status_code != 200 or "id" not in pub_data:
        logger.error(f"Failed to publish IG container {creation_id}: {pub_data}")
        raise RuntimeError(f"Instagram Publish Failed: {pub_data}")

    logger.info(f"Successfully published to Instagram! Post ID: {pub_data['id']}")
    return pub_data


def publish_carousel_to_instagram(image_urls: list[str], caption: str) -> dict:
    """
    Publishes an ordered multi-photo carousel post (up to 10 slides) to the @theslimfatty Instagram feed.
    Requires publicly accessible image_urls (e.g. S3).
    """
    if len(image_urls) < 2:
        raise ValueError("Instagram carousels require at least 2 images.")

    user_id = os.environ.get("INSTAGRAM_USER_ID")
    access_token = os.environ.get("INSTAGRAM_ACCESS_TOKEN")

    if not user_id or not access_token:
        raise ValueError("Missing INSTAGRAM_USER_ID or INSTAGRAM_ACCESS_TOKEN in environment.")

    # Meta limits carousels to 10 items
    image_urls = image_urls[:10]

    # 1. Create item containers for each slide
    child_container_ids = []
    for idx, url in enumerate(image_urls, start=1):
        item_url = f"{BASE_URL}/{user_id}/media"
        item_payload = {
            "image_url": url,
            "is_carousel_item": "true",
            "access_token": access_token,
        }
        resp = requests.post(item_url, data=item_payload, timeout=30)
        resp_data = resp.json()

        if resp.status_code != 200 or "id" not in resp_data:
            logger.error(f"Failed to create carousel child container {idx}: {resp_data}")
            raise RuntimeError(f"Instagram Carousel Child {idx} Failed: {resp_data}")

        child_container_ids.append(resp_data["id"])

    # 2. Create parent carousel container
    carousel_url = f"{BASE_URL}/{user_id}/media"
    carousel_payload = {
        "media_type": "CAROUSEL",
        "children": ",".join(child_container_ids),
        "caption": caption,
        "access_token": access_token,
    }
    resp = requests.post(carousel_url, data=carousel_payload, timeout=30)
    resp_data = resp.json()

    if resp.status_code != 200 or "id" not in resp_data:
        logger.error(f"Failed to create parent carousel container: {resp_data}")
        raise RuntimeError(f"Instagram Parent Carousel Failed: {resp_data}")

    creation_id = resp_data["id"]

    # 3. Publish carousel
    publish_url = f"{BASE_URL}/{user_id}/media_publish"
    publish_payload = {
        "creation_id": creation_id,
        "access_token": access_token,
    }
    pub_resp = requests.post(publish_url, data=publish_payload, timeout=30)
    pub_data = pub_resp.json()

    if pub_resp.status_code != 200 or "id" not in pub_data:
        logger.error(f"Failed to publish IG carousel {creation_id}: {pub_data}")
        raise RuntimeError(f"Instagram Carousel Publish Failed: {pub_data}")

    logger.info(f"Successfully published carousel to Instagram! Post ID: {pub_data['id']}")
    return pub_data

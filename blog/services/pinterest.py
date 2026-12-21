import hashlib
import json
import logging
import os
from io import BytesIO

import boto3
import requests
from botocore.exceptions import ClientError
from django.utils import timezone
from PIL import Image, ImageOps

from blog.services.caption import _extract_opening_sentences
from blog.services.gemini import clean_html

logger = logging.getLogger(__name__)

PINTEREST_API_BASE_PROD = "https://api.pinterest.com/v5"
PINTEREST_API_BASE_SANDBOX = "https://api-sandbox.pinterest.com/v5"
PINTEREST_OAUTH_TOKEN_URL = "https://api.pinterest.com/v5/oauth/token"
DEFAULT_S3_BASE = "https://the-slim-fatty-bucket.s3.us-west-1.amazonaws.com"
SITE_BASE_URL = "https://theslimfatty.com"

SLIDE_WIDTH = 1000
SLIDE_HEIGHT = 1500
MAX_CAROUSEL_SLIDES = 5
PIN_TITLE_MAX_LEN = 100
PIN_DESCRIPTION_MAX_LEN = 800
PIN_CAROUSEL_ITEM_DESC_MAX_LEN = 500
PIN_ALT_TEXT_MAX_LEN = 500


def get_pinterest_api_base() -> str:
    if os.environ.get("PINTEREST_USE_SANDBOX", "").strip().upper() == "TRUE":
        return PINTEREST_API_BASE_SANDBOX
    return PINTEREST_API_BASE_PROD


def _get_s3_base_url() -> str:
    bucket = os.environ.get("AWS_STORAGE_BUCKET_NAME")
    region = os.environ.get("AWS_S3_REGION_NAME")
    if bucket and region:
        return f"https://{bucket}.s3.{region}.amazonaws.com"
    return DEFAULT_S3_BASE


def resolve_board_id(post) -> str:
    """
    Resolves the target Pinterest board_id for a Post:
    1. Optional PINTEREST_CATEGORY_BOARD_MAP JSON env var matching post.category.
    2. Default PINTEREST_BOARD_ID env var.
    """
    raw_map = (os.environ.get("PINTEREST_CATEGORY_BOARD_MAP") or "").strip()
    if raw_map:
        try:
            board_map = json.loads(raw_map)
        except ValueError as exc:
            logger.warning("Invalid JSON in PINTEREST_CATEGORY_BOARD_MAP: %s", exc)
            board_map = {}
        if isinstance(board_map, dict):
            category_board = str(board_map.get(getattr(post, "category", "") or "", "") or "").strip()
            if category_board:
                return category_board

    default_board = (os.environ.get("PINTEREST_BOARD_ID") or "").strip()
    if default_board:
        return default_board

    raise ValueError("Missing PINTEREST_BOARD_ID (or matching PINTEREST_CATEGORY_BOARD_MAP entry) in environment.")


def get_pinterest_access_token() -> str:
    """
    Obtains a Pinterest API v5 Bearer access token:
    - If PINTEREST_REFRESH_TOKEN, PINTEREST_APP_ID, and PINTEREST_APP_SECRET are set,
      exchanges the refresh token via POST /v5/oauth/token.
    - Otherwise falls back to static PINTEREST_ACCESS_TOKEN.
    """
    refresh_token = (os.environ.get("PINTEREST_REFRESH_TOKEN") or "").strip()
    app_id = (os.environ.get("PINTEREST_APP_ID") or "").strip()
    app_secret = (os.environ.get("PINTEREST_APP_SECRET") or "").strip()

    if refresh_token and app_id and app_secret:
        resp = requests.post(
            PINTEREST_OAUTH_TOKEN_URL,
            auth=(app_id, app_secret),
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            timeout=30,
        )
        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}

        if resp.status_code != 200 or not data.get("access_token"):
            logger.error(
                "Pinterest OAuth token refresh failed (HTTP %s): %s",
                resp.status_code,
                data,
            )
            raise RuntimeError(
                f"Pinterest OAuth token refresh failed (HTTP {resp.status_code}): {data}"
            )
        return str(data["access_token"]).strip()

    static_token = (os.environ.get("PINTEREST_ACCESS_TOKEN") or "").strip()
    if static_token:
        return static_token

    raise ValueError(
        "Missing Pinterest credentials: set PINTEREST_REFRESH_TOKEN + PINTEREST_APP_ID + "
        "PINTEREST_APP_SECRET, or PINTEREST_ACCESS_TOKEN."
    )


def resolve_post_source_images(post) -> list[tuple[str, object]]:
    """
    Returns ordered, deduplicated (storage_name, FieldFile) tuples for a Post:
    Hero image first, followed by PostImage gallery ordered by (order, id), capped at 5.
    """
    sources: list[tuple[str, object]] = []
    seen: set[str] = set()

    if post.image and (post.image.name or "").strip():
        hero_name = post.image.name.strip().lstrip("/")
        seen.add(hero_name)
        sources.append((hero_name, post.image))

    for gallery_item in post.postimage_set.all().order_by("order", "id"):
        if gallery_item.image and (gallery_item.image.name or "").strip():
            gal_name = gallery_item.image.name.strip().lstrip("/")
            if gal_name not in seen:
                seen.add(gal_name)
                sources.append((gal_name, gallery_item.image))

    return sources[:MAX_CAROUSEL_SLIDES]


def crop_image_to_pinterest_2_3(raw_bytes: bytes) -> bytes:
    """
    Normalizes EXIF orientation, converts to RGB, and center-crops/resizes any image
    to an exact 2:3 (1000x1500 px) JPEG for uniform Pinterest Pin / Carousel rendering.
    """
    with Image.open(BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            rgb = background
        else:
            rgb = img.convert("RGB")

        fitted = ImageOps.fit(
            rgb,
            (SLIDE_WIDTH, SLIDE_HEIGHT),
            method=Image.Resampling.LANCZOS,
        )
        out = BytesIO()
        fitted.save(out, format="JPEG", quality=88, optimize=True, progressive=True)
        return out.getvalue()


def _read_source_image_bytes(storage_name: str, field_file) -> bytes:
    """Reads source image bytes from Django storage, falling back to public S3 URL."""
    try:
        with field_file.open("rb") as fh:
            data = fh.read()
        if data:
            return data
    except Exception as exc:
        logger.debug("Storage read fallback for '%s': %s", storage_name, exc)

    url = f"{_get_s3_base_url()}/{storage_name.lstrip('/')}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.content


def _get_s3_client():
    kwargs = {}
    region = os.environ.get("AWS_S3_REGION_NAME")
    access_key = os.environ.get("AWS_ACCESS_KEY_ID")
    secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
    if region:
        kwargs["region_name"] = region
    if access_key and secret_key:
        kwargs["aws_access_key_id"] = access_key
        kwargs["aws_secret_access_key"] = secret_key
    return boto3.client("s3", **kwargs)


def _upload_slide_to_s3(key: str, jpeg_bytes: bytes) -> str:
    """
    Uploads a prepared 1000x1500 Pinterest JPEG to S3 under pinterest/ prefix (idempotent).
    Returns the public S3 URL.
    """
    bucket = (os.environ.get("AWS_STORAGE_BUCKET_NAME") or "").strip()
    if not bucket:
        raise ValueError("Missing AWS_STORAGE_BUCKET_NAME in environment for Pinterest S3 staging.")

    s3 = _get_s3_client()
    already_exists = False
    try:
        s3.head_object(Bucket=bucket, Key=key)
        already_exists = True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code not in ("404", "NoSuchKey", "NotFound"):
            raise

    if not already_exists:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=jpeg_bytes,
            ContentType="image/jpeg",
            CacheControl="max-age=86400",
        )

    return f"{_get_s3_base_url()}/{key.lstrip('/')}"


def prepare_pinterest_slides(post, *, dry_run: bool = False) -> list[str]:
    """
    Prepares up to 5 uniform 2:3 (1000x1500) JPEG slides for a Post and stages them on S3.
    In dry_run mode, returns planned S3 staging URLs without reading or uploading bytes.
    """
    sources = resolve_post_source_images(post)
    if not sources:
        raise ValueError(f"Post '{post.title}' has no valid images.")

    s3_base = _get_s3_base_url()
    staged_urls: list[str] = []

    for idx, (storage_name, field_file) in enumerate(sources, start=1):
        if dry_run:
            staged_urls.append(f"{s3_base}/pinterest/post_{post.pk}/slide_{idx}.jpg")
            continue

        raw_bytes = _read_source_image_bytes(storage_name, field_file)
        jpeg_bytes = crop_image_to_pinterest_2_3(raw_bytes)
        digest = hashlib.sha256(jpeg_bytes).hexdigest()[:8]
        key = f"pinterest/post_{post.pk}/slide_{idx}_{digest}.jpg"
        staged_urls.append(_upload_slide_to_s3(key, jpeg_bytes))

    return staged_urls


def build_pinterest_recipe_url(post) -> str:
    """Returns canonical non-www recipe URL on https://theslimfatty.com."""
    return f"{SITE_BASE_URL}{post.get_absolute_url()}"


def build_pinterest_metadata(post) -> dict:
    """
    Builds Pinterest API v5 Pin metadata (title, description, alt_text, link).
    Uses direct https://theslimfatty.com/<slug>/ CTA (never 'link in bio').
    """
    recipe_url = build_pinterest_recipe_url(post)
    title = clean_html(post.title or "").strip()[:PIN_TITLE_MAX_LEN]
    alt_text = clean_html(post.image_alt or post.title or "").strip()[:PIN_ALT_TEXT_MAX_LEN]

    meta_desc = clean_html(post.meta_description or "").strip()
    intro_snippet = _extract_opening_sentences(clean_html(post.intro or ""), max_sentences=2, max_chars=360)

    body_parts = []
    if meta_desc:
        body_parts.append(meta_desc)
    if intro_snippet and intro_snippet.lower() not in meta_desc.lower():
        body_parts.append(intro_snippet)

    cta = f"Get the full recipe at {recipe_url}"
    body = " ".join(body_parts).strip()

    if body:
        max_body = PIN_DESCRIPTION_MAX_LEN - len(cta) - 2
        if len(body) > max_body:
            body = body[: max(0, max_body - 1)].rstrip() + "…"
        description = f"{body}\n\n{cta}"
    else:
        description = cta

    return {
        "title": title,
        "description": description[:PIN_DESCRIPTION_MAX_LEN],
        "alt_text": alt_text,
        "link": recipe_url,
    }


def build_pin_payload(
    *,
    board_id: str,
    slide_urls: list[str],
    metadata: dict,
) -> dict:
    """Builds a Pinterest API v5 POST /v5/pins JSON payload (single image or 2-5 slide carousel)."""
    if not slide_urls:
        raise ValueError("Cannot build Pinterest payload with 0 slide URLs.")

    if len(slide_urls) == 1:
        payload = {
            "board_id": board_id,
            "title": metadata["title"],
            "description": metadata["description"],
            "link": metadata["link"],
            "media_source": {
                "source_type": "image_url",
                "url": slide_urls[0],
            },
        }
        if metadata.get("alt_text"):
            payload["alt_text"] = metadata["alt_text"]
        return payload

    item_desc = metadata["description"][:PIN_CAROUSEL_ITEM_DESC_MAX_LEN]
    return {
        "board_id": board_id,
        "title": metadata["title"],
        "description": metadata["description"],
        "link": metadata["link"],
        "media_source": {
            "source_type": "multiple_image_urls",
            "index": 0,
            "items": [
                {
                    "title": metadata["title"],
                    "description": item_desc,
                    "link": metadata["link"],
                    "url": url,
                }
                for url in slide_urls[:MAX_CAROUSEL_SLIDES]
            ],
        },
    }


def publish_post_to_pinterest(post, *, dry_run: bool = False) -> dict:
    """
    End-to-end Pinterest API v5 publish pipeline for a published Post:
    - Refuses duplicate pins (unless dry_run=True)
    - Prepares up to 5 uniform 2:3 (1000x1500) JPEG slides staged on S3
    - Builds single-image or 2-5 image carousel POST /v5/pins payload linking to https://theslimfatty.com
    - Publishes via Pinterest API v5 and persists pinterest_posted_at + pinterest_pin_id
    """
    if not dry_run:
        already_pinned = post.pinterest_posted_at is not None or (
            bool(post.pk)
            and type(post)
            .objects.filter(pk=post.pk, pinterest_posted_at__isnull=False)
            .exists()
        )
        if already_pinned:
            raise ValueError(f"Post '{post.title}' was already pinned to Pinterest.")

    board_id = resolve_board_id(post)
    metadata = build_pinterest_metadata(post)
    slide_urls = prepare_pinterest_slides(post, dry_run=dry_run)
    payload = build_pin_payload(
        board_id=board_id,
        slide_urls=slide_urls,
        metadata=metadata,
    )

    if dry_run:
        return {
            "id": None,
            "dry_run": True,
            "board_id": board_id,
            "slides": len(slide_urls),
            "image_urls": slide_urls,
            "link": metadata["link"],
            "title": metadata["title"],
            "description": metadata["description"],
            "payload": payload,
        }

    access_token = get_pinterest_access_token()
    endpoint = f"{get_pinterest_api_base()}/pins"
    resp = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )
    try:
        resp_data = resp.json()
    except ValueError:
        resp_data = {"raw": resp.text}

    if resp.status_code not in (200, 201) or not resp_data.get("id"):
        logger.error(
            "Pinterest API v5 publish failed for Post %s (HTTP %s): %s",
            post.pk,
            resp.status_code,
            resp_data,
        )
        raise RuntimeError(
            f"Pinterest Pin creation failed (HTTP {resp.status_code}): {resp_data}"
        )

    pin_id = str(resp_data["id"])
    now = timezone.now()
    post.pinterest_posted_at = now
    post.pinterest_pin_id = pin_id
    post.save(update_fields=["pinterest_posted_at", "pinterest_pin_id"])

    logger.info(
        "Successfully pinned Post %s ('%s') to Pinterest (Pin ID: %s, %s slide(s), HTTP %s): %s",
        post.pk,
        post.title,
        pin_id,
        len(slide_urls),
        resp.status_code,
        resp_data,
    )

    return {
        "id": pin_id,
        "dry_run": False,
        "board_id": board_id,
        "slides": len(slide_urls),
        "image_urls": slide_urls,
        "link": metadata["link"],
        "title": metadata["title"],
        "description": metadata["description"],
        "posted_at": now,
        "response": resp_data,
    }

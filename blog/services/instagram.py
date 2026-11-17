import os
import requests
import logging

logger = logging.getLogger(__name__)

GRAPH_API_VERSION = "v26.0"
BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"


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

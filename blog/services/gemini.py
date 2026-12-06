import html
import logging
import os
import re
import time
from django.utils.html import strip_tags
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

# Gemini 4 Hydrogen first -> Flash-Lite fallbacks -> live API discovery
MODEL_CHAIN = [
    ("gemini-4-hydrogen", 5),
    ("gemini-3.5-flash-lite", 15),
    ("gemini-3.5-flash-lite", 20),
    ("gemini-3.1-flash-lite", 30),
]

# Shorter retry delays for interactive HTTP requests (e.g. Django Admin) to avoid Gunicorn/ALB timeouts
FAST_FAILOVER_DELAYS = (1, 2, 2, 0)


def clean_html(raw_text: str) -> str:
    """Converts paragraph/line breaks to newlines and strips all HTML tags and entities."""
    if not raw_text:
        return ""
    with_breaks = re.sub(r"</p>\s*<p[^>]*>", "\n\n", raw_text)
    with_breaks = re.sub(r"<br\s*/?>", "\n", with_breaks)
    return html.unescape(strip_tags(with_breaks)).strip()


def discover_cheapest_live_model(client, excluded: set[str]) -> str | None:
    """Queries the Gemini API for an active Flash-Lite, Flash, or Hydrogen text model."""
    lite_candidates = []
    standard_candidates = []
    try:
        for m in client.models.list():
            raw_name = getattr(m, "name", "") or ""
            model_id = raw_name.replace("models/", "")
            lower = model_id.lower()
            methods = getattr(m, "supported_generation_methods", []) or []

            if model_id in excluded:
                continue
            if any(
                skip in lower
                for skip in ("live", "tts", "image", "audio", "embedding", "2.5", "2.0", "1.5")
            ):
                continue
            if methods and "generateContent" not in methods:
                continue

            if "flash-lite" in lower:
                lite_candidates.append(model_id)
            elif "flash" in lower or "hydrogen" in lower:
                standard_candidates.append(model_id)
    except Exception as e:
        logger.warning(f"Failed to dynamically list Gemini models: {e}")

    if lite_candidates:
        return sorted(lite_candidates)[-1]
    if standard_candidates:
        return sorted(standard_candidates)[-1]
    return None


def generate_text(
    prompt: str,
    *,
    system_instruction: str | None = None,
    response_mime_type: str | None = None,
    temperature: float | None = None,
    fast_failover: bool = False,
) -> tuple[str | None, str | None]:
    """
    Executes a Gemini text generation prompt through MODEL_CHAIN + live model discovery.

    Returns:
        (text, model_name) on success, or (None, None) if GEMINI_API_KEY is missing or
        all models fail.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        logger.warning("Missing GEMINI_API_KEY.")
        return None, None

    client = genai.Client(api_key=api_key)
    config_kwargs = {}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if response_mime_type:
        config_kwargs["response_mime_type"] = response_mime_type
    if temperature is not None:
        config_kwargs["temperature"] = temperature
    config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

    last_error = None
    tried = set()

    for idx, (model_name, default_sleep) in enumerate(MODEL_CHAIN, start=1):
        tried.add(model_name)
        sleep_seconds = (
            FAST_FAILOVER_DELAYS[idx - 1]
            if fast_failover and idx - 1 < len(FAST_FAILOVER_DELAYS)
            else default_sleep
        )
        try:
            kwargs = {"model": model_name, "contents": prompt}
            if config is not None:
                kwargs["config"] = config
            response = client.models.generate_content(**kwargs)
            if response and response.text:
                return response.text, model_name
            raise ValueError(f"{model_name} returned an empty response.")
        except Exception as e:
            last_error = e
            logger.warning(
                f"Gemini attempt {idx}/{len(MODEL_CHAIN)} ({model_name}) failed: {e}"
            )
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

    live_fallback = discover_cheapest_live_model(client, tried)
    if live_fallback:
        try:
            logger.info(f"Falling back to dynamically discovered model: {live_fallback}")
            kwargs = {"model": live_fallback, "contents": prompt}
            if config is not None:
                kwargs["config"] = config
            response = client.models.generate_content(**kwargs)
            if response and response.text:
                return response.text, live_fallback
        except Exception as e:
            last_error = e
            logger.error(f"Discovered fallback model {live_fallback} failed: {e}")

    logger.warning(f"All Gemini models unavailable ({last_error}).")
    return None, None

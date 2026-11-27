import html
import logging
import os
import re
import time
from django.utils.html import strip_tags
from google import genai

logger = logging.getLogger(__name__)

# Cheapest Flash-Lite tier first -> backup Lite -> Gemini 4 Hydrogen -> live API discovery
MODEL_CHAIN = [
    ("gemini-3.5-flash-lite", 5),
    ("gemini-3.5-flash-lite", 15),
    ("gemini-3.1-flash-lite", 20),
    ("gemini-4-hydrogen", 30),
]

DEFAULT_FILLER_TAGS = [
    "FromScratch",
    "HomemadeFood",
    "EasyRecipes",
    "RealFood",
    "HomeCooking",
]


def _clean_html(raw_text: str) -> str:
    """Converts paragraph/line breaks to newlines and strips all HTML tags and entities."""
    if not raw_text:
        return ""
    with_breaks = re.sub(r"</p>\s*<p[^>]*>", "\n\n", raw_text)
    with_breaks = re.sub(r"<br\s*/?>", "\n", with_breaks)
    return html.unescape(strip_tags(with_breaks)).strip()


def _extract_opening_sentences(text: str, max_sentences: int = 2, max_chars: int = 260) -> str:
    """Grabs the first 1-2 clean sentences from the intro without cutting words mid-sentence."""
    if not text:
        return ""
    single_block = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", single_block)
    selected = []
    total_len = 0
    for s in sentences[:max_sentences]:
        if total_len + len(s) > max_chars and selected:
            break
        selected.append(s)
        total_len += len(s) + 1
    return " ".join(selected).strip()


def _to_camel_hashtag(label: str) -> str:
    """
    Converts any label to strict CamelCase while preserving existing internal capitals:
    'Sides & Salads' -> '#SidesSalads'
    'EasyRecipes'    -> '#EasyRecipes'
    'jasmine rice'   -> '#JasmineRice'
    """
    words = re.findall(r"[A-Za-z0-9]+", label or "")
    if not words:
        return ""
    return "#" + "".join(w[0].upper() + w[1:] for w in words)


def _build_fallback_hashtags(title: str, tags: list[str] | None = None, max_tags: int = 5) -> str:
    """Always builds exactly 5 CamelCase hashtags, ending with #TheSlimFatty."""
    candidates = []
    if tags:
        candidates.extend(tags)
    if title:
        candidates.append(title)
    candidates.extend(DEFAULT_FILLER_TAGS)

    result = []
    seen = set()
    for raw in candidates:
        tag = _to_camel_hashtag(raw)
        if not tag or len(tag) < 3:
            continue
        key = tag.lower()
        if key not in seen and key != "#theslimfatty":
            seen.add(key)
            result.append(tag)
        if len(result) >= max_tags - 1:
            break

    result.append("#TheSlimFatty")
    return " ".join(result)


def _enforce_hashtag_limit(caption: str, title: str = "", max_tags: int = 5) -> str:
    """
    Enforces exact layout:
    - Hook + description combined into one tight paragraph
    - One blank line before 'Full recipe is up on the blog — link in bio! 🍩'
    - Exactly 5 CamelCase hashtags in one row directly below the CTA (always including #TheSlimFatty)
    """
    lines = caption.strip().splitlines()
    if not lines:
        return caption

    all_tags = re.findall(r"#[A-Za-z0-9_]+", caption)
    unique_tags = []
    seen = set()

    for raw_tag in all_tags:
        camel_tag = _to_camel_hashtag(raw_tag.lstrip("#"))
        if not camel_tag or len(camel_tag) < 3:
            continue
        key = camel_tag.lower()
        if key not in seen:
            seen.add(key)
            unique_tags.append("#TheSlimFatty" if key == "#theslimfatty" else camel_tag)

    # Top up with CamelCase fillers if Gemini ever outputs fewer than 5 tags
    if len(unique_tags) < max_tags:
        for filler in ([title] if title else []) + DEFAULT_FILLER_TAGS:
            camel_tag = _to_camel_hashtag(filler)
            if not camel_tag or len(camel_tag) < 3:
                continue
            key = camel_tag.lower()
            if key not in seen and key != "#theslimfatty":
                seen.add(key)
                unique_tags.append(camel_tag)
            if len(unique_tags) >= max_tags - 1:
                break

    if "#theslimfatty" not in seen:
        unique_tags = unique_tags[: max_tags - 1] + ["#TheSlimFatty"]
    else:
        unique_tags = unique_tags[:max_tags]

    body_lines = [line.strip() for line in lines if line.strip() and not re.fullmatch(r"(\s*#[A-Za-z0-9_]+)+\s*", line)]
    cta = "Full recipe is up on the blog — link in bio! 🍩"
    story_lines = [line for line in body_lines if "link in bio" not in line.lower()]
    story_paragraph = " ".join(story_lines).strip()

    if story_paragraph:
        return f"{story_paragraph}\n\n{cta}\n{' '.join(unique_tags)}"
    return f"{cta}\n{' '.join(unique_tags)}"


def _discover_cheapest_live_model(client, excluded: set[str]) -> str | None:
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
            if any(skip in lower for skip in ("live", "tts", "image", "audio", "embedding", "2.5", "2.0", "1.5")):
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


def generate_caption(
    title: str,
    description: str = "",
    ingredients: str = "",
    tags: list[str] | None = None,
) -> str:
    """
    Generates a clean plain-text Instagram caption (always 5 CamelCase hashtags) for @theslimfatty.
    Falls back to a sanitized 2-sentence plain-text intro snippet with 5 dynamic CamelCase hashtags
    if all Gemini models are unavailable.
    """
    clean_title = _clean_html(title)
    clean_description = _clean_html(description)
    clean_ingredients = _clean_html(ingredients)

    api_key = os.environ.get("GEMINI_API_KEY")
    if api_key:
        client = genai.Client(api_key=api_key)

        prompt = f"""
        You are writing an engaging Instagram caption for the food blog account @theslimfatty.
        The tone is punchy, approachable, and fun.

        Recipe: {clean_title}
        Description: {clean_description}
        Ingredients: {clean_ingredients}

        Format strictly like this:
        - Paragraph 1: 1 catchy hook line with 1-2 food emojis followed immediately on the same paragraph by a 1-2 sentence description of the dish.
        - Blank line
        - Line 2: "Full recipe is up on the blog — link in bio! 🍩"
        - Line 3 (no blank line above): A single row of exactly 5 relevant CamelCase food hashtags separated by spaces (ALWAYS 5 hashtags, always include #TheSlimFatty).

        Output ONLY the final caption text. Do not include markdown code fences, quotes, or conversational preamble.
        """

        last_error = None
        tried = set()

        for idx, (model_name, sleep_seconds) in enumerate(MODEL_CHAIN, start=1):
            tried.add(model_name)
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                if response and response.text:
                    cleaned = _clean_html(response.text)
                    return _enforce_hashtag_limit(cleaned, title=clean_title, max_tags=5)
                raise ValueError(f"{model_name} returned an empty response.")
            except Exception as e:
                last_error = e
                logger.warning(f"Gemini attempt {idx}/{len(MODEL_CHAIN)} ({model_name}) failed: {e}")
                if sleep_seconds > 0:
                    time.sleep(sleep_seconds)

        live_fallback = _discover_cheapest_live_model(client, tried)
        if live_fallback:
            try:
                logger.info(f"Falling back to dynamically discovered model: {live_fallback}")
                response = client.models.generate_content(
                    model=live_fallback,
                    contents=prompt,
                )
                if response and response.text:
                    cleaned = _clean_html(response.text)
                    return _enforce_hashtag_limit(cleaned, title=clean_title, max_tags=5)
            except Exception as e:
                last_error = e
                logger.error(f"Discovered fallback model {live_fallback} failed: {e}")

        logger.warning(f"All Gemini models unavailable ({last_error}). Using sanitized plain-text fallback.")
    else:
        logger.warning("Missing GEMINI_API_KEY. Using sanitized plain-text fallback.")

    # Clean plain-text fallback: title + first 2 sentences of intro in one paragraph + blank line + CTA + 5 CamelCase tags
    opening = _extract_opening_sentences(clean_description, max_sentences=2)
    story_paragraph = f"{clean_title} 🔥🍽️ {opening}".strip() if opening else f"{clean_title} 🔥🍽️"
    hashtag_block = _build_fallback_hashtags(clean_title, tags=tags, max_tags=5)

    return (
        f"{story_paragraph}\n\n"
        "Full recipe is up on the blog — link in bio! 🍩\n"
        f"{hashtag_block}"
    )
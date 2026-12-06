from datetime import datetime, timezone
from functools import lru_cache
import json
import logging
from pathlib import Path
import re

from django.db.models.functions import Length

from blog.models import Post, landy_custom_sanitizer
from blog.services.gemini import clean_html, generate_text

logger = logging.getLogger(__name__)

VOICE_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "post_intro_voice.md"
HUMAN_VOICE_CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
MIN_VOICE_INTRO_CHARS = 450


@lru_cache(maxsize=1)
def get_voice_system_instruction() -> str:
    """Loads Nicole's cached Voice DNA system instruction from prompts/post_intro_voice.md."""
    return VOICE_PROMPT_PATH.read_text(encoding="utf-8").strip()


def _clamp_text(text: str, max_length: int = 150) -> str:
    """Normalizes whitespace and trims cleanly at a word boundary to <= max_length chars."""
    cleaned = re.sub(r"\s+", " ", clean_html(text or "")).strip()
    if len(cleaned) <= max_length:
        return cleaned
    trimmed = cleaned[: max_length - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not trimmed:
        trimmed = cleaned[: max_length - 1]
    return f"{trimmed}…"


def _normalize_intro_html(raw_intro: str) -> str:
    """
    Ensures the intro is clean paragraph HTML compatible with django-prose-editor
    and sanitized through landy_custom_sanitizer.
    """
    text = (raw_intro or "").strip()
    if not text:
        return ""

    # If the model returned plain text without block tags, wrap paragraphs in <p>...</p>
    if not re.search(r"<(p|h[2-6]|ul|ol|blockquote)\b", text, flags=re.IGNORECASE):
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        text = "".join(f"<p>{p.replace(chr(10), ' ')}</p>" for p in paragraphs)

    return landy_custom_sanitizer(text)


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _fetch_random_voice_examples(
    exclude_post_id: int | None = None,
    limit: int = 5,
) -> list[dict]:
    """
    Dynamically samples up to `limit` random human-written Post.intro examples
    published before Dec 1, 2026 with cleaned intro length >= 450 chars.
    Degrades gracefully if fewer than `limit` qualifying posts exist.
    """
    qs = (
        Post.objects.filter(status=1, created_on__lt=HUMAN_VOICE_CUTOFF)
        .exclude(intro__isnull=True)
        .exclude(intro="")
        .annotate(_raw_intro_len=Length("intro"))
        .filter(_raw_intro_len__gte=MIN_VOICE_INTRO_CHARS)
    )
    if exclude_post_id:
        qs = qs.exclude(pk=exclude_post_id)

    examples = []
    # Fetch a small random buffer so we still reach `limit` after stripping HTML tags
    for post in qs.order_by("?")[: max(limit * 4, 20)]:
        intro_plain = clean_html(post.intro or "")
        if len(intro_plain) < MIN_VOICE_INTRO_CHARS:
            continue
        examples.append(
            {
                "title": post.title,
                "intro_excerpt": intro_plain[:750],
            }
        )
        if len(examples) >= limit:
            break
    return examples


def generate_post_fields(
    *,
    title: str,
    recipe_html: str = "",
    existing_intro: str = "",
    author_notes: str = "",
    category: str = "",
    exclude_post_id: int | None = None,
    regenerate: bool = False,
) -> dict:
    """
    Generates an intro (ProseEditor-ready HTML), SEO meta_description (<=150 chars),
    and hero image_alt (<=150 chars) for a recipe post using the centralized Gemini service.
    """
    clean_title = clean_html(title)
    clean_recipe = clean_html(recipe_html)
    clean_existing_intro = clean_html(existing_intro)
    clean_author_notes = clean_html(author_notes)[:2000]

    if not clean_title and not clean_recipe:
        raise ValueError("Please enter a recipe title or ingredients/instructions first.")

    voice_examples = _fetch_random_voice_examples(
        exclude_post_id=exclude_post_id,
        limit=5,
    )
    style_block = ""
    if voice_examples:
        lines = [
            f'### Example: "{ex["title"]}"\n{ex["intro_excerpt"]}'
            for ex in voice_examples
        ]
        style_block = (
            "Randomly sampled human-written intros by Nicole (mirror the voice, rhythm, "
            "and sharp, expressive vocabulary — do NOT reuse their anecdotes or copy phrases):\n\n"
            + "\n\n".join(lines)
        )

    if clean_existing_intro and regenerate:
        existing_note = (
            "\nPrevious AI draft to replace (do NOT repeat its opening hook, structure, or phrasing — "
            "write a completely fresh, noticeably different angle and wording):\n"
            f"{clean_existing_intro[:500]}\n"
        )
    elif clean_existing_intro:
        existing_note = (
            "\nRough manual notes from Nicole (weave these ideas into a polished 2-paragraph intro):\n"
            f"{clean_existing_intro[:500]}\n"
        )
    else:
        existing_note = ""

    author_notes_block = ""
    if clean_author_notes:
        author_notes_block = (
            "\nAUTHOR'S ROUGH NOTES:\n"
            "Look past any typos, fragments, or shorthand below, and naturally weave ALL of "
            "these real story beats, details, and references into the 2–3 paragraph intro in "
            "Nicole's voice (keep step-by-step recipe instructions out of the intro):\n"
            f"{clean_author_notes}\n"
        )

    category_line = f"Category: {category}\n" if category else ""

    prompt = f"""
{style_block}

Now generate copy for this recipe:
Title: {clean_title}
{category_line}Recipe (Ingredients & Instructions):
{clean_recipe[:3500]}
{author_notes_block}{existing_note}
Return a single JSON object with EXACTLY these three string keys:
1. "intro_html": Usually 3 substantial, well-developed paragraphs (or 2 meaty ones) totaling ~1,100–1,600 chars—with occasional shorter, punchier 2-paragraph intros (~750–1,050 chars) for super simple recipes—wrapped in <p>...</p> tags with organic paragraph length variation in Nicole's exact voice. You may use <strong> or <em> sparingly. Do not include headings, lists, or the recipe steps themselves.
2. "meta_description": A compelling, natural SEO meta description strictly under 145 characters (hard max 150 chars). No quotes around it.
3. "image_alt": A concise, descriptive, accessible alt text describing the finished dish photo strictly under 145 characters (hard max 150 chars). Do not start with "Image of" or "Photo of".

Output ONLY valid JSON.
""".strip()

    raw_text, model_used = generate_text(
        prompt,
        system_instruction=get_voice_system_instruction(),
        response_mime_type="application/json",
        temperature=0.95 if regenerate else 0.85,
        fast_failover=True,
    )
    if not raw_text:
        raise RuntimeError(
            "AI generation is currently unavailable (check GEMINI_API_KEY or try again in a moment)."
        )

    try:
        parsed = json.loads(_strip_json_fences(raw_text))
    except json.JSONDecodeError as exc:
        logger.error(f"Failed to parse Gemini JSON payload: {exc} | raw={raw_text[:300]}")
        raise RuntimeError("AI returned an unexpected format. Please try again.") from exc

    if not isinstance(parsed, dict):
        raise RuntimeError("AI returned an unexpected payload structure. Please try again.")

    intro_html = _normalize_intro_html(parsed.get("intro_html", ""))
    meta_description = _clamp_text(parsed.get("meta_description", ""), max_length=150)
    image_alt = _clamp_text(parsed.get("image_alt", ""), max_length=150)

    return {
        "intro_html": intro_html,
        "meta_description": meta_description,
        "image_alt": image_alt,
        "model": model_used or "gemini",
    }

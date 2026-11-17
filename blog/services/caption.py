import os
import time
import logging
from google import genai

logger = logging.getLogger(__name__)


def generate_caption(title: str, description: str = "", ingredients: str = "") -> str:
    """
    Generates an Instagram caption with hashtags for @theslimfatty using Gemini.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY in environment.")

    client = genai.Client(api_key=api_key)

    prompt = f"""
    You are writing an engaging Instagram caption for the food blog account @theslimfatty.
    The tone is punchy, approachable, and fun.

    Recipe: {title}
    Description: {description}
    Ingredients: {ingredients}

    Format strictly like this:
    - 1 catchy hook line with 1-2 food emojis
    - 1-2 sentence description of the dish
    - A quick call to action: "Full recipe is up on the blog — link in bio! 🍩"
    - A clean block of 5-8 relevant food hashtags

    Output ONLY the final caption text. Do not include markdown code fences, quotes, or conversational preamble.
    """

    for attempt in range(1, 4):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            if response and response.text:
                return response.text.strip()
        except Exception as e:
            logger.warning(f"Gemini attempt {attempt}/3 failed: {e}")
            if attempt < 3:
                time.sleep(attempt * 2)

    # Fallback caption if all 3 retries encounter transient errors
    logger.warning("Gemini unavailable after 3 attempts. Using fallback metadata caption.")
    desc_snippet = f"\n\n{description}" if description else ""
    return (
        f"{title} 🔥🍽️"
        f"{desc_snippet}\n\n"
        "Full recipe is up on the blog — link in bio! 🍩\n\n"
        "#theslimfatty #recipes #homemade #foodie #baking"
    )

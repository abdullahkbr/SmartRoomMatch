"""Gemini Service — Room Analyst"""

import json
import logging
import time

from google import genai
from google.genai import types

from app.services.json_utils import extract_json

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gemini-2.0-flash"

# Step 3 of the sequential scene pipeline (see scene_pipeline.py). Reviews/
# refines the combined Step1(HF)+Step2(Groq) JSON against the actual image.
_REFINE_PROMPT = """You are the final reviewer in a 3-step room-scene analysis pipeline.
The image is {width}x{height} pixels.

Step 1 (vision model) detected these entities:
{step1_json}

Step 2 (spatial reasoning) computed these zones:
{step2_json}

Review both outputs against the actual image. Fix incorrect boxes, remove
hallucinated items, add anything clearly visible but missed, and merge
everything into ONE final list of items.

Return ONLY a single JSON object, no prose, no markdown, in exactly this shape:
{{
  "items": [
    {{"type": "wall|door|window|blocked|placeable|furniture", "box": [x, y, w, h], "label": "short name", "color_hex": "#RRGGBB"}}
  ]
}}

Use these default colors unless a more specific one is obviously better:
wall=#1E90FF (blue), door=#FF8C00 (orange), window=#00CED1 (cyan),
blocked=#FF0000 (red), placeable=#00C853 (green), furniture=#8E24AA (purple).

Output raw JSON only — no code fences, no explanation."""

_PROMPT = """You are an expert interior designer and room analyst. Analyze this room photo carefully.

{cv_block}

Provide a DETAILED structured analysis with these exact sections:

**ROOM TYPE & STYLE:**
State the room type (bedroom/living room/study/etc.) and design style (modern/traditional/minimalist/bohemian/industrial/etc.). Be specific.

**FURNITURE INVENTORY:**
List every piece of furniture you can see with its position (left/right/center/corner/against wall). Include approximate size (small/medium/large).

**COLOR PALETTE:**
Identify the 3-5 dominant colors in the room. Include walls, floor, and major furniture colors.

**ROOM CONDITION & CLUTTER:**
Rate clutter level (1-5, where 1=very tidy, 5=very cluttered). Note any items that should be rearranged.

**FREE SPACE ASSESSMENT:**
Describe where the empty/open floor areas are. Estimate if the room can fit: a sofa, a dining table, a wardrobe, a desk.

**FURNITURE RECOMMENDATIONS:**
Based on the room style and free space, recommend 3-5 specific furniture pieces that would improve this room. For each:
- Item name
- Why it suits this room
- Suggested position

Be precise and specific. Do not mention products by brand. Focus only on what is visible."""


class GeminiService:
    """Role: Primary Room Analyst Extracts structured room intelligence: furniture inventory, style, colors, space assessment."""

    def __init__(self, api_key: str, model: str = _DEFAULT_MODEL) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model

    def describe(self, image_path: str, context: str = "") -> str:
        """Returns a structured multi-section room analysis."""
        try:
            image_bytes = open(image_path, "rb").read()
            ext = image_path.rsplit(".", 1)[-1].lower()
            mime_map = {
                "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "png": "image/png",  "webp": "image/webp",
            }
            mime_type = mime_map.get(ext, "image/jpeg")

            cv_block = ""
            if context:
                cv_block = (
                    f"Computer-vision pre-analysis (YOLOv8 + OpenCV detections — use as grounding):\n"
                    f"{context}\n\n"
                )

            prompt = _PROMPT.format(cv_block=cv_block)

            response = self._client.models.generate_content(
                model=self._model,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                    prompt,
                ],
            )
            return (response.text or "").strip()
        except Exception as exc:
            logger.warning("Gemini describe() failed: %s", exc)
            return ""

    def refine_scene(self, image_path: str, step1: dict, step2: dict, width: int, height: int) -> dict:
        """STEP 3 of the sequential scene pipeline."""
        try:
            image_bytes = open(image_path, "rb").read()
            ext = image_path.rsplit(".", 1)[-1].lower()
            mime_map = {
                "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "png": "image/png",  "webp": "image/webp",
            }
            mime_type = mime_map.get(ext, "image/jpeg")

            prompt = _REFINE_PROMPT.format(
                width=width,
                height=height,
                step1_json=json.dumps(step1, ensure_ascii=False),
                step2_json=json.dumps(step2, ensure_ascii=False),
            )

            contents = [
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt,
            ]

            # Gemini occasionally returns a transient 503 ("model overloaded")
            # — retry a couple of times with backoff before giving up.
            last_exc: Exception | None = None
            for attempt in range(3):
                try:
                    response = self._client.models.generate_content(
                        model=self._model, contents=contents,
                    )
                    text = (response.text or "").strip()
                    parsed = extract_json(text)
                    if not parsed:
                        logger.warning("Gemini refine_scene() — could not parse JSON from response")
                    return parsed
                except Exception as exc:
                    last_exc = exc
                    if "503" not in str(exc) and "UNAVAILABLE" not in str(exc):
                        raise
                    if attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
            raise last_exc
        except Exception as exc:
            logger.warning("Gemini refine_scene() failed: %s", exc)
            return {}

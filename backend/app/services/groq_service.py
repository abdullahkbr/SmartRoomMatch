"""Groq Service — Furniture Placement Advisor"""

import base64
import json
import logging

from groq import Groq

from app.services.json_utils import extract_json

logger = logging.getLogger(__name__)

_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

_ZONE_TEXT_MODEL = "openai/gpt-oss-120b"

_ZONE_PROMPT = """You are a spatial-reasoning engine for room-layout analysis. The image is {width}x{height} pixels.

Below is a JSON list of detected room entities (walls, doors, windows, furniture, objects, humans)
with pixel-coordinate bounding boxes, produced by a vision model in a prior step:

{entities_json}

Your task: compute spatial zones for furniture placement.
1. "blocked_zones" — areas that should NOT have new furniture placed: each wall/door/window/
   existing-furniture/object footprint, expanded with a small padding margin (10-20px) so
   nothing overlaps doorways, windows, or existing items.
2. "placeable_zones" — remaining clear floor areas large enough for new furniture
   (estimate a bounding box and an approximate area in square pixels).

Return ONLY a single JSON object, no prose, no markdown, in exactly this shape:
{{
  "blocked_zones": [
    {{"box": [x, y, w, h], "label": "short name", "reason": "why this is blocked"}}
  ],
  "placeable_zones": [
    {{"box": [x, y, w, h], "label": "short name", "est_area": 0}}
  ]
}}

Output raw JSON only — no code fences, no explanation."""

_PROMPT = """You are a professional interior designer and furniture placement expert. 
Analyze this room photo to create a furniture placement and shopping plan.

{cv_block}

Provide analysis in these EXACT sections:

**SPATIAL ANALYSIS:**
Identify the room dimensions category (small <10m²/ medium 10-20m²/ large >20m²).
Describe the traffic flow paths (how people move through the room).
Note any architectural features (windows, doors, alcoves, built-ins).

**CURRENT FURNITURE PLACEMENT ISSUES:**
List 2-4 specific problems with the current furniture arrangement (if any).
Example: "The bed blocks the window, reducing natural light" or "No clear path from door to closet".

**PLACEMENT RECOMMENDATIONS:**
For each FREE floor area you can see, suggest what furniture would fit best there:
- Zone location (e.g., "left corner near window")
- Recommended furniture type (e.g., "study desk with chair")  
- Reason (e.g., "benefits from natural light, quiet corner")

**SHOPPING LIST:**
Based on the room's needs and style, list 5 specific furniture items to purchase:
1. [Item name] — [Purpose] — [Priority: High/Medium/Low]
2. [Item name] — [Purpose] — [Priority: High/Medium/Low]
(continue for 5 items)

**ROOM IMPROVEMENT SCORE:**
Rate the current room: X/10
After implementing your recommendations it would be: Y/10
Key reason for improvement: [one sentence]

Be practical, specific, and actionable."""


class GroqService:
    """Role: Furniture Placement Advisor & Shopping List Generator Uses Llama 4 Scout Vision for spatial analysis and placement planning."""

    def __init__(self, api_key: str, model: str = _VISION_MODEL) -> None:
        self._client = Groq(api_key=api_key)
        self._model = model

    def describe(self, image_path: str, context: str = "") -> str:
        """Returns a detailed placement plan and shopping list."""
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
                    f"Computer-vision pre-analysis (YOLOv8 + OpenCV — use as grounding):\n"
                    f"{context}\n\n"
                )

            prompt = _PROMPT.format(cv_block=cv_block)
            b64_image = base64.b64encode(image_bytes).decode("utf-8")

            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64_image}",
                                },
                            },
                            {
                                "type": "text",
                                "text": prompt,
                            },
                        ],
                    }
                ],
                max_tokens=800,
                temperature=0.2,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as exc:
            logger.warning("Groq describe() failed: %s", exc)
            return ""

    def plan_zones(self, entities: dict, width: int, height: int) -> dict:
        """STEP 2 of the sequential scene pipeline."""
        try:
            entities_json = json.dumps(entities, ensure_ascii=False)
            prompt = _ZONE_PROMPT.format(
                width=width, height=height, entities_json=entities_json
            )
            response = self._client.chat.completions.create(
                model=_ZONE_TEXT_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=2500,
                temperature=0.1,
            )
            text = (response.choices[0].message.content or "").strip()
            parsed = extract_json(text)
            if not parsed:
                logger.warning("Groq plan_zones() — could not parse JSON from response")
            return parsed
        except Exception as exc:
            logger.warning("Groq plan_zones() failed: %s", exc)
            return {}

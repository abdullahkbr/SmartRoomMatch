"""HuggingFace Service — Style Classifier & Aesthetic Advisor"""

import base64
import logging
from pathlib import Path

from huggingface_hub import InferenceClient

from app.services.json_utils import extract_json

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "meta-llama/Llama-4-Scout-17B-16E-Instruct"

_DEFAULT_VISION_MODEL = "meta-llama/Llama-4-Scout-17B-16E-Instruct"

_SCENE_PROMPT = """You are a computer-vision room-scene detector. The image is {width}x{height} pixels.

Identify EVERY visible structural element and object in the room: walls, doors, windows,
existing furniture, movable objects, and humans/people.

Return ONLY a single JSON object, no prose, no markdown, in exactly this shape:
{{
  "objects": [
    {{"label": "short name, e.g. 'sofa'", "type": "wall|door|window|furniture|object|human", "box": [x, y, w, h], "confidence": 0.0}}
  ]
}}

Rules:
- box is [x, y, width, height] in PIXEL coordinates within the {width}x{height} image, top-left origin.
- confidence is a float between 0 and 1.
- Include as many distinct elements as you can identify.
- Output raw JSON only — no code fences, no explanation."""

_PROMPT = """You are an interior design style expert and aesthetic consultant.
Analyze this room photo for its design aesthetic and style characteristics.

{cv_block}

Provide your analysis in these EXACT sections:

**STYLE CLASSIFICATION:**
Primary style: [one of: Modern, Contemporary, Traditional, Minimalist, Maximalist, 
Scandinavian, Industrial, Bohemian, Mid-Century Modern, Rustic, Transitional, Eclectic]
Secondary style influences: [list 1-2 secondary styles if applicable]
Confidence: [High/Medium/Low] — [one sentence reason]

**LIGHTING ANALYSIS:**
Natural light: [Abundant/Moderate/Limited] — direction: [North/South/East/West/Unknown]
Artificial lighting: [describe what's visible]
Lighting recommendation: [one specific improvement]

**COLOR HARMONY:**
Current scheme: [Monochromatic/Analogous/Complementary/Triadic/Neutral/Mixed]
Works well: [what color combinations are successful]
Clashes or issues: [any color problems]
Suggested accent color: [one color that would enhance the room]

**DECOR ACCESSORIES:**
List 5 specific decor accessories that would enhance this room's style:
1. [Item] — [Why it fits the style]
2. [Item] — [Why it fits the style]  
3. [Item] — [Why it fits the style]
4. [Item] — [Why it fits the style]
5. [Item] — [Why it fits the style]

**STYLE UPGRADE PRIORITY:**
Most impactful single change to improve this room's aesthetic: [specific actionable advice]
Estimated visual impact: [High/Medium/Low]

**FURNITURE STYLE TAGS:**
List 8-10 tags describing what furniture style to look for:
Example: [wood-toned, upholstered, low-profile, neutral-fabric, metal-legs, ...]"""


class HuggingFaceService:
    """Role: Style Classifier & Aesthetic Advisor Analyzes room aesthetic, lighting, color harmony."""

    def __init__(
        self,
        api_key: str,
        model: str = _DEFAULT_MODEL,
        vision_model: str = _DEFAULT_VISION_MODEL,
    ) -> None:
        self._client = InferenceClient(token=api_key, provider="auto")
        self._model = model
        self._vision_model = vision_model or model

    def describe(self, image_path: str, context: str = "") -> str:
        """Returns style classification, lighting analysis, color harmony, decor recommendations, and furniture style tags."""
        try:
            path = Path(image_path)
            image_bytes = path.read_bytes()
            ext = path.suffix.lower().lstrip(".")
            mime_map = {
                "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "png": "image/png",  "webp": "image/webp",
            }
            mime_type = mime_map.get(ext, "image/jpeg")
            b64 = base64.b64encode(image_bytes).decode("utf-8")

            cv_block = ""
            if context:
                cv_block = (
                    f"Computer-vision pre-analysis (YOLOv8 + OpenCV — use as grounding):\n"
                    f"{context}\n\n"
                )

            prompt = _PROMPT.format(cv_block=cv_block)

            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64}",
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
                max_tokens=800,
            )
            text = (response.choices[0].message.content or "").strip()
            if not text:
                logger.warning("HuggingFace describe() returned empty caption")
            return text
        except Exception as exc:
            msg = str(exc)
            if "403" in msg or "sufficient permissions" in msg.lower():
                logger.warning(
                    "HuggingFace describe() failed: token lacks Inference Providers "
                    "permission. Create a new token at huggingface.co/settings/tokens "
                    "with 'Make calls to the Inference Providers' enabled. Detail: %s",
                    exc,
                )
            else:
                logger.warning("HuggingFace describe() failed: %s", exc)
            return ""

    def detect_scene(self, image_path: str, width: int, height: int) -> dict:
        """STEP 1 of the sequential scene pipeline."""
        try:
            path = Path(image_path)
            image_bytes = path.read_bytes()
            ext = path.suffix.lower().lstrip(".")
            mime_map = {
                "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "png": "image/png",  "webp": "image/webp",
            }
            mime_type = mime_map.get(ext, "image/jpeg")
            b64 = base64.b64encode(image_bytes).decode("utf-8")

            prompt = _SCENE_PROMPT.format(width=width, height=height)

            response = self._client.chat.completions.create(
                model=self._vision_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64}",
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
                max_tokens=1500,
                temperature=0.1,
            )
            text = (response.choices[0].message.content or "").strip()
            parsed = extract_json(text)
            if not parsed:
                logger.warning("HuggingFace detect_scene() — could not parse JSON from response")
            return parsed
        except Exception as exc:
            logger.warning("HuggingFace detect_scene() failed: %s", exc)
            return {}

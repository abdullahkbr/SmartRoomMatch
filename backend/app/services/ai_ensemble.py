"""AI Ensemble Service — Full Potential Multi-Model Room Intelligence"""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# ── Master synthesis prompt ────────────────────────────────────────────────
_SYNTHESIZE_PROMPT = (
    "You are the lead AI coordinator for SmartRoomMatch, a furniture e-commerce platform.\n"
    "Three specialized AI models have analyzed a room photo. Your job is to synthesize "
    "their findings into ONE comprehensive, actionable Room Intelligence Report.\n\n"
    "{cv_block}"
    "=== ANALYSIS FROM 3 SPECIALIZED AI MODELS ===\n\n"
    "{descriptions}\n\n"
    "=== YOUR TASK: MASTER ROOM INTELLIGENCE REPORT ===\n\n"
    "Write a unified report with these exact sections. Be specific, actionable, and non-repetitive:\n\n"
    "**🏠 ROOM SUMMARY:**\n"
    "2-3 sentences: room type, style, current condition, and key characteristic.\n\n"
    "**📦 DETECTED FURNITURE:**\n"
    "Bullet list of all furniture currently in the room with positions.\n\n"
    "**🎨 STYLE & COLORS:**\n"
    "Design style + dominant color palette + one color recommendation.\n\n"
    "**📐 SPACE OPPORTUNITIES:**\n"
    "List 2-3 specific empty zones with what furniture fits there best.\n\n"
    "**🛒 TOP 5 FURNITURE RECOMMENDATIONS:**\n"
    "Numbered list. For each item:\n"
    "  [Number]. [Furniture name] | [Where to place it] | [Why it's needed] | Priority: [High/Medium/Low]\n\n"
    "**✨ QUICK WINS (Decor):**\n"
    "3 small accessories/decor items that would immediately improve the room (rugs, plants, lighting, etc.).\n\n"
    "**📊 ROOM SCORE:**\n"
    "Current: X/10 | After recommendations: Y/10 | Key improvement: [one sentence]\n\n"
    "Keep the report concise but complete. Every section must have content."
)


@dataclass
class EnsembleResult:
    """Holds all individual role-based analyses + the synthesized master report."""
    gemini_description:      str = ""   # Room Analyst output
    groq_description:        str = ""   # Placement Advisor output
    huggingface_description: str = ""   # Style Specialist output
    combined_description:    str = ""   # Master synthesized report
    models_used:             list[str] = field(default_factory=list)
    model_count:             int = 0


class AIEnsemble:
    """Orchestrates 3 specialized AI roles in parallel, then synthesizes a master Room Intelligence Report for SmartRoomMatch."""

    def __init__(
        self,
        gemini_service=None,
        groq_service=None,
        huggingface_service=None,
    ) -> None:
        self._gemini      = gemini_service
        self._groq        = groq_service
        self._huggingface = huggingface_service
        self._executor    = ThreadPoolExecutor(max_workers=3)

    def describe(self, image_path: str, context: str = "") -> EnsembleResult:
        """Runs all 3 AI roles in parallel, then synthesizes a master report."""
        result = EnsembleResult()
        futures = {}

        # ── Dispatch all 3 roles in parallel ──────────────────────────────
        if self._gemini is not None:
            futures["gemini"] = self._executor.submit(
                self._safe_describe, self._gemini, image_path, "Gemini (Room Analyst)", context
            )

        if self._groq is not None:
            futures["groq"] = self._executor.submit(
                self._safe_describe, self._groq, image_path, "Groq (Placement Advisor)", context
            )

        if self._huggingface is not None:
            futures["huggingface"] = self._executor.submit(
                self._safe_describe, self._huggingface, image_path, "HuggingFace (Style Specialist)", context
            )

        # ── Collect results ───────────────────────────────────────────────
        for name, future in futures.items():
            try:
                desc = future.result(timeout=60)
            except Exception as exc:
                logger.warning("AI Ensemble — %s timed out or failed: %s", name, exc)
                desc = ""

            if name == "gemini":
                result.gemini_description = desc
            elif name == "groq":
                result.groq_description = desc
            elif name == "huggingface":
                result.huggingface_description = desc

            if desc:
                result.models_used.append(name)

        result.model_count = len(result.models_used)

        # ── Role-labelled descriptions for synthesizer ────────────────────
        role_labels = {
            "Gemini (Room Analyst)":           result.gemini_description,
            "Groq (Placement Advisor)":        result.groq_description,
            "HuggingFace (Style Specialist)":  result.huggingface_description,
        }
        active = {k: v for k, v in role_labels.items() if v}

        if len(active) == 0:
            result.combined_description = ""
        elif len(active) == 1:
            result.combined_description = list(active.values())[0]
        else:
            result.combined_description = self._synthesize(active, context)

        logger.info(
            "AI Ensemble complete — %d/%d models responded: %s",
            result.model_count,
            len(futures),
            result.models_used,
        )

        return result

    def _safe_describe(self, service, image_path: str, name: str, context: str) -> str:
        """Wrapper that catches all exceptions and returns empty string."""
        try:
            try:
                desc = service.describe(image_path, context=context)
            except TypeError:
                desc = service.describe(image_path)
            if desc:
                logger.info("AI Ensemble — %s returned %d chars", name, len(desc))
            else:
                logger.warning("AI Ensemble — %s returned empty", name)
            return desc
        except Exception as exc:
            logger.warning("AI Ensemble — %s failed: %s", name, exc)
            return ""

    def _synthesize(self, descriptions: dict[str, str], context: str = "") -> str:
        """Use the strongest available text model (Groq 70B / Gemini fallback) to merge all 3 specialized analyses into one Master Report."""
        desc_text = "\n\n".join(
            f"--- {name} ---\n{text}" for name, text in descriptions.items()
        )
        cv_block = ""
        if context:
            cv_block = (
                f"=== COMPUTER-VISION DETECTIONS (ground truth) ===\n{context}\n\n"
            )
        prompt = _SYNTHESIZE_PROMPT.format(
            cv_block=cv_block,
            descriptions=desc_text,
        )

        # ── Try Groq 70B first (fastest + excellent at synthesis) ─────────
        if self._groq is not None:
            try:
                response = self._groq._client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=1200,
                    temperature=0.15,
                )
                combined = (response.choices[0].message.content or "").strip()
                if combined:
                    logger.info("Synthesis via Groq 70B — %d chars", len(combined))
                    return combined
            except Exception as exc:
                logger.warning("Synthesis via Groq failed: %s", exc)

        # ── Fallback: Gemini ──────────────────────────────────────────────
        if self._gemini is not None:
            try:
                response = self._gemini._client.models.generate_content(
                    model=self._gemini._model,
                    contents=[prompt],
                )
                combined = (response.text or "").strip()
                if combined:
                    logger.info("Synthesis via Gemini — %d chars", len(combined))
                    return combined
            except Exception as exc:
                logger.warning("Synthesis via Gemini failed: %s", exc)

        # ── Last resort: concatenate ──────────────────────────────────────
        return "\n\n".join(
            f"[{name}]\n{text}" for name, text in descriptions.items()
        )

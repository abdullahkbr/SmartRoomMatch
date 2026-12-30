"""ScenePipeline — 3-step room-scene analysis (Step2 + Step3 run in PARALLEL)."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait as futures_wait, FIRST_EXCEPTION

from app.services.overlay_renderer import draw_overlay

logger = logging.getLogger(__name__)

_TYPE_COLOR_HEX = {
    "wall":      "#1E90FF",
    "door":      "#FF8C00",
    "window":    "#00CED1",
    "blocked":   "#FF0000",
    "placeable": "#00C853",
    "furniture": "#8E24AA",
    "object":    "#8E24AA",
    "human":     "#FFD700",
}


class ScenePipeline:
    """Orchestrates Step1(HF) -> [Step2(Groq) || Step3(Gemini)] -> overlay render."""

    # Max wall-clock time to wait for Step2/Step3 before falling back —
    # Gemini's free tier can silently stall for minutes under rate limiting.
    STEP_TIMEOUT_SECONDS = 20

    def __init__(self, huggingface_service=None, groq_service=None, gemini_service=None) -> None:
        self._hf    = huggingface_service
        self._groq  = groq_service
        self._gemini = gemini_service

    # ── Public entry point ────────────────────────────────────────────────

    def analyze(self, image_path: str, resized_image_path: str) -> dict:
        """Runs the full pipeline against `resized_image_path` and renders the final overlay onto `image_path`."""
        timings: dict[str, float] = {}
        width, height = self._probe_dimensions(resized_image_path)

        # ── Step 1 — HuggingFace: structured entity detection ─────────────
        t0    = time.perf_counter()
        step1 = self._run_step1(resized_image_path, width, height)
        timings["step1_hf_seconds"] = round(time.perf_counter() - t0, 3)
        logger.info("ScenePipeline Step1 done in %.2fs", timings["step1_hf_seconds"])

        # ── Steps 2 & 3 — Groq + Gemini concurrently ─────────────────────
        step2, step3, t2, t3 = self._run_steps_parallel(
            resized_image_path, step1, width, height
        )
        timings["step2_groq_seconds"]   = t2
        timings["step3_gemini_seconds"] = t3
        logger.info(
            "ScenePipeline Step2=%.2fs || Step3=%.2fs  (parallel wall-clock ~%.2fs)",
            t2, t3, max(t2, t3),
        )

        final_items = self._resolve_final_items(step1, step2, step3)

        # ── Render overlay onto the processed image ────────────────────────
        try:
            draw_overlay(resized_image_path, final_items, image_path)
        except Exception as exc:
            logger.warning("ScenePipeline: overlay render failed (non-fatal): %s", exc)

        timings["total_seconds"] = round(
            timings["step1_hf_seconds"] + max(t2, t3), 3
        )
        logger.info("ScenePipeline total wall-clock: %.2fs", timings["total_seconds"])

        return {
            "step1":   step1,
            "step2":   step2,
            "step3":   step3,
            "items":   final_items,
            "timings": timings,
        }

    # ── Parallel launcher ─────────────────────────────────────────────────

    def _run_steps_parallel(
        self,
        image_path: str,
        step1: dict,
        width: int,
        height: int,
    ) -> tuple[dict, dict, float, float]:
        """Fires Step 2 (Groq) and Step 3 (Gemini) concurrently in a 2-thread pool."""
        step2_out: dict = {"blocked_zones": [], "placeable_zones": []}
        step3_out: dict = {}
        t2 = 0.0
        t3 = 0.0

        def _timed_step2() -> tuple[dict, float]:
            ts = time.perf_counter()
            return self._run_step2(step1, width, height), round(time.perf_counter() - ts, 3)

        def _timed_step3() -> tuple[dict, float]:
            ts = time.perf_counter()
            # Groq zone data not yet available — pass empty placeholder; Gemini
            # uses image pixels + Step1 entities for its primary reasoning.
            return self._run_step3(image_path, step1, {}, width, height), round(time.perf_counter() - ts, 3)

        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai_step")
        f2 = pool.submit(_timed_step2)
        f3 = pool.submit(_timed_step3)
        futures_wait([f2, f3], timeout=self.STEP_TIMEOUT_SECONDS)
        pool.shutdown(wait=False)

        if f2.done():
            try:
                step2_out, t2 = f2.result()
            except Exception as exc:
                logger.warning("ScenePipeline Step2 thread raised (non-fatal): %s", exc)
        else:
            t2 = self.STEP_TIMEOUT_SECONDS
            logger.warning("ScenePipeline Step2 timed out after %ss — using empty result.", self.STEP_TIMEOUT_SECONDS)

        if f3.done():
            try:
                step3_out, t3 = f3.result()
            except Exception as exc:
                logger.warning("ScenePipeline Step3 thread raised (non-fatal): %s", exc)
        else:
            t3 = self.STEP_TIMEOUT_SECONDS
            logger.warning("ScenePipeline Step3 timed out after %ss — using empty result.", self.STEP_TIMEOUT_SECONDS)

        return step2_out, step3_out, t2, t3

    # ── Step implementations (each non-fatal) ─────────────────────────────

    def _run_step1(self, image_path: str, width: int, height: int) -> dict:
        if self._hf is None:
            logger.info("ScenePipeline Step1: HuggingFace service not configured — skipping.")
            return {"objects": []}
        try:
            result = self._hf.detect_scene(image_path, width, height)
            if not result or "objects" not in result:
                logger.warning("ScenePipeline Step1: HF returned no usable JSON — using empty result.")
                return {"objects": []}
            if not isinstance(result.get("objects"), list):
                result["objects"] = []
            return result
        except Exception as exc:
            logger.warning("ScenePipeline Step1 failed (non-fatal): %s", exc)
            return {"objects": []}

    def _run_step2(self, step1: dict, width: int, height: int) -> dict:
        if self._groq is None:
            logger.info("ScenePipeline Step2: Groq service not configured — skipping.")
            return {"blocked_zones": [], "placeable_zones": []}
        try:
            result = self._groq.plan_zones(step1, width, height)
            if not result:
                logger.warning("ScenePipeline Step2: Groq returned no usable JSON — using empty result.")
                return {"blocked_zones": [], "placeable_zones": []}
            result.setdefault("blocked_zones", [])
            result.setdefault("placeable_zones", [])
            if not isinstance(result["blocked_zones"], list):
                result["blocked_zones"] = []
            if not isinstance(result["placeable_zones"], list):
                result["placeable_zones"] = []
            return result
        except Exception as exc:
            logger.warning("ScenePipeline Step2 failed (non-fatal): %s", exc)
            return {"blocked_zones": [], "placeable_zones": []}

    def _run_step3(self, image_path: str, step1: dict, step2: dict, width: int, height: int) -> dict:
        if self._gemini is None:
            logger.info("ScenePipeline Step3: Gemini service not configured — skipping.")
            return {}
        try:
            result = self._gemini.refine_scene(image_path, step1, step2, width, height)
            if not result or not isinstance(result.get("items"), list):
                logger.warning("ScenePipeline Step3: Gemini returned no usable JSON — will fall back to step1/step2.")
                return {}
            return result
        except Exception as exc:
            logger.warning("ScenePipeline Step3 failed (non-fatal): %s", exc)
            return {}

    # ── Merging ───────────────────────────────────────────────────────────

    def _resolve_final_items(self, step1: dict, step2: dict, step3: dict) -> list[dict]:
        """Prefer Gemini's (Step 3) refined items list."""
        items = step3.get("items") if step3 else None
        if isinstance(items, list) and items:
            return items

        logger.info("ScenePipeline: Step3 unavailable — falling back to Step1/Step2 merge.")
        fallback: list[dict] = []

        for obj in step1.get("objects", []) or []:
            box = obj.get("box")
            if not box or len(box) != 4:
                continue
            obj_type = str(obj.get("type", "object")).lower()
            fallback.append({
                "type":      obj_type,
                "box":       box,
                "label":     obj.get("label", obj_type),
                "color_hex": _TYPE_COLOR_HEX.get(obj_type, "#8E24AA"),
            })

        for zone in step2.get("blocked_zones", []) or []:
            box = zone.get("box")
            if not box or len(box) != 4:
                continue
            fallback.append({
                "type":      "blocked",
                "box":       box,
                "label":     zone.get("label", "blocked"),
                "color_hex": _TYPE_COLOR_HEX["blocked"],
            })

        for zone in step2.get("placeable_zones", []) or []:
            box = zone.get("box")
            if not box or len(box) != 4:
                continue
            fallback.append({
                "type":      "placeable",
                "box":       box,
                "label":     zone.get("label", "placeable"),
                "color_hex": _TYPE_COLOR_HEX["placeable"],
            })

        return fallback

    # ── Helpers ───────────────────────────────────────────────────────────

    def _probe_dimensions(self, image_path: str) -> tuple[int, int]:
        try:
            import cv2
            image = cv2.imread(image_path)
            if image is None:
                return (1280, 720)
            h, w = image.shape[:2]
            return (w, h)
        except Exception:
            return (1280, 720)

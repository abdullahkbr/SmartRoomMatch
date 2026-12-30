"""Quick check that Gemini, Groq, and HuggingFace vision APIs respond."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")


def _sample_image() -> Path:
    uploads = ROOT / "storage" / "uploads"
    images = sorted(uploads.glob("*_original.*"))
    if not images:
        raise SystemExit("No sample images in storage/uploads/")
    return images[0]


def main() -> None:
    img = str(_sample_image())
    print(f"Using image: {img}\n")

    from app.services.gemini_service import GeminiService
    from app.services.groq_service import GroqService
    from app.services.huggingface_service import HuggingFaceService

    checks = [
        (
            "Gemini",
            GeminiService(
                os.getenv("GEMINI_API_KEY", ""),
                os.getenv("GEMINI_MODEL", "gemini-flash-latest"),
            ),
        ),
        (
            "Groq",
            GroqService(
                os.getenv("GROQ_API_KEY", ""),
                os.getenv("GROQ_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct"),
            ),
        ),
        (
            "HuggingFace",
            HuggingFaceService(
                os.getenv("HF_API_KEY", ""),
                os.getenv("HF_MODEL", "Salesforce/blip-image-captioning-base"),
            ),
        ),
    ]

    ok = 0
    for name, service in checks:
        print(f"=== {name} ===")
        try:
            desc = service.describe(img)
        except Exception as exc:  # pragma: no cover
            print(f"FAIL: {exc}\n")
            continue
        if desc:
            ok += 1
            print(f"OK ({len(desc)} chars): {desc[:220]}...\n" if len(desc) > 220 else f"OK: {desc}\n")
        else:
            print("EMPTY — check API key, model ID, quota, or token permissions\n")

    print(f"Result: {ok}/3 APIs returned a description")
    raise SystemExit(0 if ok >= 2 else 1)


if __name__ == "__main__":
    main()

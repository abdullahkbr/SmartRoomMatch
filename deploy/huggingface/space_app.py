"""Entry point for a Hugging Face Space built with the Gradio SDK on the free CPU tier.

The Space does not use Gradio itself. Hugging Face runs this file and expects something to answer on
port 7860, so it starts the RoomFit FastAPI backend there. The file has a different name from the
backend's `app` package on purpose, so the two cannot shadow each other.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(HERE, "backend")

# The backend uses paths relative to its own folder (storage/uploads and so on).
os.chdir(BACKEND)
sys.path.insert(0, BACKEND)

import uvicorn  # noqa: E402

from app.main import app  # noqa: E402

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")))

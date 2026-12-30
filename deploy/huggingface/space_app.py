"""Entry point for a Hugging Face Space built with the Gradio SDK (free accounts get ZeroGPU only).

The Space does not use Gradio for the product. Hugging Face runs this file and expects something to answer
on port 7860, so it starts the RoomFit FastAPI backend there and mounts a tiny Gradio page next to it at
/ui. ZeroGPU insists on at least one @spaces.GPU function, so there is a no-op one that does nothing and
never uses a GPU: the whole backend runs on the Space's CPU.

The file has a different name from the backend's `app` package on purpose, so the two cannot shadow each other.
"""
import os
import sys

# ZeroGPU wants `spaces` imported before torch. It is only installed on Hugging Face.
try:
    import spaces
except ImportError:  # running anywhere else
    spaces = None

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(HERE, "backend")

# The backend uses paths relative to its own folder (storage/uploads and so on).
os.chdir(BACKEND)
sys.path.insert(0, BACKEND)

import gradio as gr  # noqa: E402
import uvicorn  # noqa: E402

from app.main import app as api  # noqa: E402


def _status() -> str:
    return "RoomFit backend is running. API documentation: /docs"


# A GPU function that never touches the GPU, only so ZeroGPU finds one at start-up.
_status_gpu = spaces.GPU(_status) if spaces is not None else _status

with gr.Blocks(title="RoomFit backend") as demo:
    gr.Markdown("# RoomFit backend\nThe API is served from this Space. Open `/docs` for the documentation.")
    out = gr.Textbox(label="Status", interactive=False)
    gr.Button("Check").click(_status_gpu, None, out)

app = gr.mount_gradio_app(api, demo, path="/ui")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")))

"""Entry point for a Hugging Face Space built with the Gradio SDK (free accounts get ZeroGPU only).

The Space does not use Gradio for the product. Hugging Face runs this file and expects something to answer
on port 7860, so it starts the RoomFit FastAPI backend there and mounts a tiny Gradio page next to it at
/ui. ZeroGPU insists on at least one @spaces.GPU function, so there is a no-op one that does nothing and
never uses a GPU: the whole backend runs on the Space's CPU.

The file has a different name from the backend's `app` package on purpose, so the two cannot shadow each other.
"""
import os
import socket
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

def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def _pick_port() -> int:
    """Hugging Face expects 7860. Some environments set PORT or GRADIO_SERVER_PORT to something else,
    and another process may already hold a port, so take the first free one and say which in the log."""
    candidates = []
    for value in (os.environ.get("GRADIO_SERVER_PORT"), "7860", os.environ.get("PORT")):
        if value and value.isdigit() and int(value) not in candidates:
            candidates.append(int(value))
    print(f"[space_app] GRADIO_SERVER_PORT={os.environ.get('GRADIO_SERVER_PORT')} PORT={os.environ.get('PORT')}", flush=True)
    for port in candidates:
        free = _port_is_free(port)
        print(f"[space_app] port {port}: {'free' if free else 'in use'}", flush=True)
        if free:
            return port
    return candidates[0]


if __name__ == "__main__":
    chosen = _pick_port()
    print(f"[space_app] starting the API on port {chosen}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=chosen)

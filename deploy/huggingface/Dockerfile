# RoomFit backend for a Hugging Face Docker Space (free CPU, 16 GB RAM).
# Build context = the folder made by prepare_space.ps1: it holds backend/ and frontend/assets/.
FROM python:3.12-slim

# OpenCV and torch need these system libraries.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Hugging Face runs Spaces as user 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/home/user/.cache/huggingface \
    TORCH_HOME=/home/user/.cache/torch

WORKDIR /home/user/app

# CPU-only torch (the default wheel is the multi-GB CUDA build, which this Space cannot use).
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

# Everything else from requirements.txt, minus packages only used for tests and thumbnail rendering.
COPY --chown=user backend/requirements.txt /tmp/requirements.txt
RUN grep -viE '^(playwright|pytest|rembg)' /tmp/requirements.txt > /tmp/requirements.run.txt \
 && pip install --no-cache-dir -r /tmp/requirements.run.txt

# Download the two pretrained models at build time so a cold start does not have to.
# If this step fails the backend still downloads them on first start.
RUN python -c "import open_clip; open_clip.create_model_and_transforms('ViT-B-32', pretrained='laion2b_s34b_b79k')" \
 && python -c "from transformers import SegformerImageProcessor as P, SegformerForSemanticSegmentation as M; n='nvidia/segformer-b0-finetuned-ade-512-512'; P.from_pretrained(n); M.from_pretrained(n)"

COPY --chown=user backend backend
COPY --chown=user frontend frontend

WORKDIR /home/user/app/backend
RUN mkdir -p storage/uploads storage/processed storage/products

EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]

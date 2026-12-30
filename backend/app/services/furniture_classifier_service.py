"""Furniture Classifier Service — custom-trained model (not pretrained-as-is)."""

import json
import logging
from pathlib import Path

import torch
import torch.nn as nn
import torchvision.transforms as T
from PIL import Image
from torchvision import models

logger = logging.getLogger(__name__)

_MODEL_DIR = Path(__file__).resolve().parents[2] / "storage" / "trained_model"
_WEIGHTS_PATH = _MODEL_DIR / "furniture_classifier.pth"
_CLASSES_PATH = _MODEL_DIR / "classes.json"

_TRANSFORM = T.Compose([
    T.Resize((224, 224)),
    T.ToTensor(),
    T.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


class FurnitureClassifierService:
    """Lazy-loads the fine-tuned ResNet18 once and reuses it for every call."""

    def __init__(self) -> None:
        self._model = None
        self._classes: list[str] = []
        self._device = torch.device("cpu")

    def _load(self) -> None:
        if self._model is not None:
            return
        if not _WEIGHTS_PATH.exists() or not _CLASSES_PATH.exists():
            raise FileNotFoundError(
                f"Trained model files not found in {_MODEL_DIR}. "
                "Expected furniture_classifier.pth and classes.json."
            )

        with open(_CLASSES_PATH) as f:
            self._classes = json.load(f)

        model = models.resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, len(self._classes))
        state_dict = torch.load(_WEIGHTS_PATH, map_location=self._device)
        model.load_state_dict(state_dict)
        model.eval()

        self._model = model
        logger.info("FurnitureClassifierService: loaded model with %d classes.", len(self._classes))

    def classify(self, image: Image.Image, top_k: int = 3) -> list[dict]:
        """Returns the top_k predicted subcategories with confidence scores, e.g. [{"subcategory": "sofas", "confidence": 0.62}, ...]"""
        self._load()
        tensor = _TRANSFORM(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            logits = self._model(tensor)
            probs = torch.softmax(logits, dim=1).squeeze(0)

        top_probs, top_idxs = torch.topk(probs, min(top_k, len(self._classes)))
        return [
            {"subcategory": self._classes[idx], "confidence": round(float(p), 4)}
            for p, idx in zip(top_probs, top_idxs)
        ]

    @property
    def is_available(self) -> bool:
        return _WEIGHTS_PATH.exists() and _CLASSES_PATH.exists()

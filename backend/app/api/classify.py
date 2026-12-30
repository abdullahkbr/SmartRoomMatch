"""POST /api/classify-furniture Uploads a photo of a single furniture item and returns the top predicted subcategories using our own fine-tuned ResNet18 (trained on Colab GPU on this project's 480-image catalog) — useful for auto-tagging new product photos when adding them to the catalog."""

import io
import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel

from app.services.furniture_classifier_service import FurnitureClassifierService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["classify"])


class ClassificationOut(BaseModel):
    subcategory: str
    confidence: float


def get_classifier_service() -> FurnitureClassifierService:
    raise NotImplementedError("FurnitureClassifierService not wired — check main.py")


@router.post(
    "/classify-furniture",
    response_model=list[ClassificationOut],
    summary="Classify a furniture photo into one of 24 known subcategories",
)
async def classify_furniture(
    file: UploadFile = File(...),
    classifier: FurnitureClassifierService = Depends(get_classifier_service),
):
    if classifier is None:
        raise HTTPException(status_code=503, detail="Furniture classifier is not available.")

    raw_bytes = await file.read()
    try:
        image = Image.open(io.BytesIO(raw_bytes))
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read image file.")

    try:
        results = classifier.classify(image, top_k=3)
    except Exception as exc:
        logger.warning("classify_furniture failed: %s", exc)
        raise HTTPException(status_code=500, detail="Classification failed.")

    return [ClassificationOut(**r) for r in results]

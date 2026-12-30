"""FastAPI application — 30% milestone."""

import asyncio
import logging
import logging.handlers
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.products import router as products_router
from app.api.orders import router as orders_router
from app.api.verification import router as verification_router
from app.api.account import router as account_router
from app.api.discounts import admin_router as admin_discounts_router, router as discounts_router
from app.api.admin import router as admin_router
from app.api.events import router as events_router
from app.api.feedback import router as feedback_router
from app.api.reviews import router as reviews_router, featured_router
from app.api.classify import router as classify_router, get_classifier_service
from app.api.upload import router as upload_router, get_image_processor
from app.api.payments import router as payments_router
from app.api.room3d import router as room3d_router, get_room3d_service
from app.api.layout import router as layout_router
from app.config import get_settings
from app.core.error_handlers import register_error_handlers
from app.db.session import Base, engine
from app.db import models  # noqa: F401 — registers models on Base.metadata
from app.services.gemini_service import GeminiService
from app.services.groq_service import GroqService
from app.services.huggingface_service import HuggingFaceService
from app.services.scene_pipeline import ScenePipeline
from app.services.image_processor import ImageProcessor
from app.core import log_redaction
from app.services.image_validator import ImageValidator
from app.services.aruco_detector import ArucoDetector
from app.services.clip_service import ClipService
from app.services.recommendation_service import RecommendationService
from app.services.furniture_classifier_service import FurnitureClassifierService
from app.cv.metrology import FloorMetrology
from app.services.room_3d_service import Room3DService


def _configure_logging(settings) -> None:
    Path("logs").mkdir(exist_ok=True)
    root = logging.getLogger()
    if root.handlers:
        log_redaction.install()
        return
    root.setLevel(settings.LOG_LEVEL)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)
    fh = logging.handlers.RotatingFileHandler("logs/app.log", maxBytes=5_000_000, backupCount=3)
    fh.setFormatter(fmt)
    root.addHandler(fh)
    # Payment credentials (Safepay tracker, signature, keys) never reach a log
    # handler, including through uvicorn's access log and httpx's request log.
    log_redaction.install()


def create_app() -> FastAPI:
    settings = get_settings()
    _configure_logging(settings)
    logger = logging.getLogger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # ── Database ────────────────────────────────────────────────
        try:
            Base.metadata.create_all(bind=engine)
            from app.db.seed import ensure_dimension_columns, ensure_order_columns, ensure_order_indexes
            ensure_dimension_columns()
            ensure_order_columns()
            ensure_order_indexes()
            logger.info("[OK] Database tables ready (products, orders)")
        except Exception as exc:
            logger.warning("[FAIL] Database init failed: %s", exc)

        # ── Build AI services (each one is optional / non-fatal) ──────

        # 1. Gemini
        gemini = None
        if settings.GEMINI_ENABLED and settings.GEMINI_API_KEY:
            try:
                gemini = GeminiService(
                    api_key=settings.GEMINI_API_KEY,
                    model=settings.GEMINI_MODEL,
                )
                logger.info("[OK] Gemini service initialised (model=%s)", settings.GEMINI_MODEL)
            except Exception as exc:
                logger.warning("[FAIL] Gemini init failed -- running without it: %s", exc)
        else:
            logger.info("[SKIP] Gemini disabled or key not configured -- skipping.")

        # 2. Groq (Llama 3.2 Vision)
        groq = None
        if settings.GROQ_ENABLED and settings.GROQ_API_KEY:
            try:
                groq = GroqService(
                    api_key=settings.GROQ_API_KEY,
                    model=settings.GROQ_MODEL,
                )
                logger.info("[OK] Groq service initialised (model=%s)", settings.GROQ_MODEL)
            except Exception as exc:
                logger.warning("[FAIL] Groq init failed -- running without it: %s", exc)
        else:
            logger.info("[SKIP] Groq disabled or key not configured -- skipping.")

        # 3. Hugging Face
        hf = None
        if settings.HF_ENABLED and settings.HF_API_KEY:
            try:
                hf = HuggingFaceService(
                    api_key=settings.HF_API_KEY,
                    model=settings.HF_MODEL,
                    vision_model=settings.HF_VISION_MODEL,
                )
                logger.info("[OK] HuggingFace service initialised (model=%s, vision_model=%s)",
                            settings.HF_MODEL, settings.HF_VISION_MODEL)
            except Exception as exc:
                logger.warning("[FAIL] HuggingFace init failed -- running without it: %s", exc)
        else:
            logger.info("[SKIP] HuggingFace disabled or key not configured -- skipping.")

        # 4. Sequential Scene Pipeline — Step1(HF) -> Step2(Groq) -> Step3(Gemini)
        scene_pipeline = None
        if any([gemini, groq, hf]):
            scene_pipeline = ScenePipeline(
                huggingface_service=hf,
                groq_service=groq,
                gemini_service=gemini,
            )
            active = [n for n, s in [("HuggingFace", hf), ("Groq", groq), ("Gemini", gemini)] if s]
            logger.info("[OK] ScenePipeline initialised with %d/3 steps available: %s", len(active), active)
        else:
            logger.info("[SKIP] No AI services configured -- ScenePipeline disabled.")

        # 5. Recommendation engine — CLIP visual similarity against the catalog
        recommendation_service = None
        try:
            clip_service = ClipService()
            recommendation_service = RecommendationService(clip_service)
            recommendation_service.ensure_catalog_embeddings()
            logger.info("[OK] RecommendationService ready (CLIP catalog embeddings loaded)")
        except Exception as exc:
            logger.warning("[FAIL] RecommendationService init failed -- running without it: %s", exc)

        processor = ImageProcessor(
            settings=settings,
            validator=ImageValidator(settings),
            aruco_detector=ArucoDetector(),
            scene_pipeline=scene_pipeline,
            recommendation_service=recommendation_service,
            floor_metrology=FloorMetrology(marker_size_cm=settings.MARKER_SIZE_CM),
        )
        logger.info("[OK] FloorMetrology ready (marker_size_cm=%s)", settings.MARKER_SIZE_CM)

        # Load the detectors now rather than during the first scan. Non-fatal:
        # a model that will not load is reported and the scan falls back, as before.
        try:
            loaded = processor.preload_models()
            logger.info("[OK] Detectors preloaded: %s",
                        ", ".join(f"{k} {v}s" if v is not None else f"{k} unavailable"
                                  for k, v in loaded.items()))
        except Exception as exc:
            logger.warning("[FAIL] Detector preload failed -- loading on first scan: %s", exc)

        # 6. Custom-trained furniture classifier (fine-tuned on Colab GPU)
        classifier_service = None
        try:
            classifier_service = FurnitureClassifierService()
            if classifier_service.is_available:
                logger.info("[OK] FurnitureClassifierService ready (custom-trained ResNet18)")
            else:
                logger.info("[SKIP] Trained model files not found -- classify endpoint disabled.")
                classifier_service = None
        except Exception as exc:
            logger.warning("[FAIL] FurnitureClassifierService init failed: %s", exc)
            classifier_service = None

        # 7. 3D room view — pure OpenCV/NumPy, reads what the upload saved
        room3d_service = Room3DService(settings.UPLOAD_DIR, settings.PROCESSED_DIR)

        # Override the dependencies so the routes receive the real services
        app.dependency_overrides[get_image_processor] = lambda: processor
        app.dependency_overrides[get_room3d_service] = lambda: room3d_service
        app.dependency_overrides[get_classifier_service] = lambda: classifier_service
        expiry_task = None
        if settings.ORDER_EXPIRY_SWEEP_S > 0:
            from app.services.order_expiry import sweep_forever
            expiry_task = asyncio.create_task(sweep_forever(settings.ORDER_EXPIRY_SWEEP_S))
            logger.info("[OK] Order expiry sweep every %ss (unpaid Safepay orders expire after %s min)",
                        settings.ORDER_EXPIRY_SWEEP_S, settings.ORDER_EXPIRY_MINUTES)
        else:
            logger.info("[SKIP] Order expiry sweep off -- run scripts/expire_unpaid_orders.py from cron.")

        logger.info("%s ready", settings.APP_NAME)
        yield
        if expiry_task is not None:
            expiry_task.cancel()
            try:
                await expiry_task
            except asyncio.CancelledError:
                pass
        app.dependency_overrides.clear()

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        lifespan=lifespan,
    )

    # ── CORS ────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Error handlers ─────────────────────────────────────────────────
    register_error_handlers(app)

    # ── Routers ────────────────────────────────────────────────────────
    app.include_router(products_router)
    app.include_router(orders_router)
    app.include_router(verification_router)
    app.include_router(account_router)
    app.include_router(discounts_router)
    app.include_router(admin_discounts_router)
    app.include_router(admin_router)
    app.include_router(events_router)
    app.include_router(feedback_router)
    app.include_router(reviews_router)
    app.include_router(featured_router)
    app.include_router(classify_router)
    app.include_router(upload_router)
    app.include_router(payments_router)
    app.include_router(room3d_router)
    app.include_router(layout_router)

    # ── Static file serving for uploaded + processed images ─────────────
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    Path(settings.PROCESSED_DIR).mkdir(parents=True, exist_ok=True)
    app.mount("/uploads",   StaticFiles(directory=settings.UPLOAD_DIR),   name="uploads")
    app.mount("/processed", StaticFiles(directory=settings.PROCESSED_DIR), name="processed")
    # Images for products added through the admin dashboard. Created on
    # boot so the mount never fails on a fresh clone.
    _products_dir = Path("storage/products")
    _products_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/product-images", StaticFiles(directory=str(_products_dir)), name="product-images")

    # ── Health check ────────────────────────────────────────────────────
    @app.get("/", tags=["health"])
    def root():
        return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "healthy"}

    return app


app = create_app()

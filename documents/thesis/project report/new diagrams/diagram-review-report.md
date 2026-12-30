# Diagram Review Report

## Review Scope

The implemented project was compared with the diagrams in `D:\Desktop\100%\docs\project report\diagrams` and the project source in `D:\Desktop\100%\fyp-for-me`.

## Existing Diagram Review

| Existing Diagram | Review Result | Required Changes | New Diagram Created |
|---|---|---|---|
| Use Case Diagram | Incorrect | Remove planned favourites and discount flows, add 3D layout, reviews/votes and administrator use cases, and use a system boundary. | Yes |
| Activity Diagram | Incorrect | Replace EasyPaisa-style and planned feedback flow with the actual room validation, analysis, 3D, cart and COD/Safepay checkout workflow. | Yes |
| Class Diagram | Incorrect | Remove invented database/cardinality-heavy class model; replace with actual SQLAlchemy models and principal service classes with verified attributes and methods. | Yes |
| Sequence Diagram | Incorrect | Replace EasyPaisa, long planned module chain and fabricated feedback ordering with actual `/api/upload`, image processing, recommendation and database interactions. | Yes |
| Architecture Diagram | Correct in broad form / incomplete | Retain the layered architecture concept but add room-3D/layout services, reviews/feedback/events and Safepay/SMTP, and remove EasyPaisa as the primary implementation. | Yes |
| ERD | Incorrect | Replace invented order-item, user, payment and discount tables with actual `products`, `orders`, `reviews`, `feedback`, `room_layouts`, and `events` models. | Yes |
| DFD Level 0 | Incorrect / incomplete | Replace planned entities and routes with the actual system, optional AI services, Safepay and PostgreSQL/file storage. | Yes |
| DFD Level 1 | Incorrect / incomplete | Add 3D/layout and feedback/review processes and actual stores. | Yes |
| DFD Level 2 | Incorrect / incomplete | Rebase recommendation process on CLIP ranking, hard filters and per-zone fit checking. | Yes |
| Package Diagram | Incomplete | Add actual backend packages and remove planned-only package relationships. | Yes |
| State Transition Diagram | Mostly usable / incomplete | Add the actual room-analysis and 3D-layout states; remove discount-only and planned feedback assumptions. | Yes |

## Project Code Inspected

- `backend/app/main.py` — application wiring and API routers.
- `backend/app/db/models.py` — actual SQLAlchemy entities.
- `backend/app/db/session.py` — database session setup.
- `backend/app/api/products.py`, `upload.py`, `room3d.py`, `layout.py`, `orders.py`, `payments.py`, `reviews.py`, `feedback.py`, `admin.py`, `events.py`.
- `backend/app/services/image_processor.py`, `image_validator.py`, `aruco_detector.py`, `object_detector.py`, `room_analyser.py`, `scene_pipeline.py`, `recommendation_service.py`, `layout_service.py`, `room_3d_service.py`, `safepay.py`, `mailer.py`.
- `backend/app/cv/camera_pose.py`, `metrology.py`, `back_wall.py`, `zones.py`, `free_space.py`.
- `frontend/assets/js/pages/scannerPage.js`, `roomViewPage.js`.
- Existing test files, especially `test_zone_fit.py` and `test_safepay.py`.

## Verified Implementation Facts

- The system is guest checkout based; no user-account table or service is implemented.
- Actual SQLAlchemy entities are `Product`, `Order`, `Review`, `Feedback`, `RoomLayout`, and `Event`.
- `Order.items` is a JSONB list; no separate order-items table exists.
- `Event.product_id`, `Review.product_id`, and `Feedback.product_id` are logical references; the models do not declare foreign-key constraints.
- Room layouts are keyed by a unique scan upload ID.
- The room workflow uploads one photo, validates it, detects markers/objects/zones, ranks products, checks fit, reconstructs a textured 3D room and supports layout editing.
- The external AI scene pipeline is optional.
- Safepay is a hosted sandbox/payment integration; test Safepay code uses a fake gateway and fake database.
- NayaPay and Cash on Delivery are also implemented payment choices; EasyPaisa is not the actual Safepay implementation.
- Favourites and discount functionality are not implemented in the current code.
- Live-camera WebXR AR is not implemented; the actual result is photo-based 3D visualization.

## Assumptions and Unresolved Questions

- Payment choice names and availability are configuration-dependent, so the architecture labels Safepay and NayaPay/COD separately but does not claim a real transaction was made.
- No real order placement or live database order transaction was performed for diagram review.
- The model did not infer a relationship between `RoomLayout`, `Order`, or `Feedback` as an enforced database foreign key; none is declared.
- The original diagrams are preserved unchanged in `diagrams`; all replacements are written only to `new diagrams`.

## Deliverables

Each corrected diagram has a high-resolution PNG and a Mermaid `.mmd` source in `new diagrams`.

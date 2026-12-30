# Diagram validation report

Official project title: **Augmented Reality Based E-Commerce Platform for Furniture**. Application name: **RoomFit**.

All eleven diagrams in `output/` were drawn from the current source code of `D:\Desktop\100%\fyp-for-me` (read only, no code was changed, no backend was started, no database was contacted). Neither the old embedded diagrams nor the 12 December set in `docs\project report\new diagrams` was reused; both are untouched.

## Method

1. Facts were read from the code with `ast` (classes, attributes, methods, base classes), from the SQLAlchemy metadata (tables, columns, keys, indexes; the DDL was compiled offline for PostgreSQL), from the routers (`@router.*` decorators) and from the import statements.
2. Each diagram is a Python script in `src/` that draws on a canvas of exactly the printed width (6.27 in) with Matplotlib, so the printed font size equals the size set in the script. Outputs are a vector PDF (fonts embedded) and a 300 dpi PNG in `output/`.
3. `src/verify_against_source.py` re-checks the claims of the diagrams against the code. Its output is `verification_output.txt`: **ALL CHECKS PASSED**.
4. Each script validates its own layout: no text outside the canvas, every label inside its shape, no two labels overlapping. The results are in `layout_validation_output.txt` (all `OK`).
5. Every diagram was also inspected visually as a PNG.

Style: white background, black text, black borders and black connectors, no colour banners, no decoration.

## Per diagram

| # | Diagram | Source files used | What was checked | Known limits |
|---|---|---|---|---|
| 1 | Use case | `api/*.py` routers, `api/admin.py`, `api/payments.py`, `services/mailer.py`, the frontend pages | Every use case has a router or page; actors are the customer, the administrator, Safepay and the mail server; `include` for analysing the photograph and sending e-mail, `extend` for the discount code and Safepay | Coupons have no administration screen, so no coupon use case is drawn for the administrator |
| 2 | Class | `services/image_processor.py`, `image_validator.py`, `aruco_detector.py`, `object_detector.py`, `room_analyser.py`, `recommendation_service.py`, `clip_service.py`, `layout_service.py`, `room_3d_service.py`, `scene_cache.py`, `cv/scene_parse.py`, `cv/depth.py`, `db/models.py` | Every class, attribute and operation name exists (verify script). Composition for objects that `ImageProcessor.__init__` creates itself, aggregation for those it receives, dependency for `RecommendationService` to `Product` and `Feedback`, generalization of the seven entities to `Base`. No multiplicities, no ERD notation | Only the principal classes are drawn; parameter lists are shortened with an ellipsis; the entity boxes show column names only |
| 3 | Sequence | `scannerPage.js`, `api/upload.py`, `services/image_processor.py`, `services/recommendation_service.py` | Message order follows `ImageProcessor.process`; progress polling follows `GET /api/upload/progress/{id}` | Camera pose, free space and the optional depth step are inside `ImageProcessor` and are not separate participants |
| 4 | Activity | `scannerPage.js`, `api/upload.py`, `image_processor.py`, `recommendation_service.py`, `api/coupons.py`, `api/orders.py`, `api/payments.py`, `checkoutPage.js` | Decisions: photograph readable, accepted by the server, any product fits, discount code, Safepay selected | The administration workflow is not drawn |
| 6 | Package | all `import` statements of `backend/app` and `frontend/assets/js` | Drawn dependency set equals the import set found (verify script) | `app.main` is a module and appears only as a note |
| 7 | Architecture | `main.py`, `api/*.py`, `services/*.py`, `cv/*.py`, `requirements.txt`, `room3dViewer.js` | Technologies named exist in the requirements; the optional cloud models are dashed | MiDaS is shown as optional because it loads only when its files are on the disk |
| 8 | ERD | `db/models.py` compiled offline | Seven tables with 21, 14, 6, 8, 6, 7 and 4 columns, no foreign keys, unique code, unique scan identifier, unique partial index on the Safepay reference | Relationships are logical references and are drawn dashed because the schema declares no foreign key |
| 9 | DFD level 0 | routers, `payments.py`, `mailer.py` | Four external entities; every flow has a router | |
| 10 | DFD level 1 | routers and services | Seven processes, seven stores (D1 to D7); a store is repeated next to each process that uses it so that no flow crosses another | Smallest text is 6.0 pt |
| 11 | DFD level 2 | `recommendation_service.py`, `layout_service.py` | Five steps of process 3.0; same store identifiers as level 1 | |

## Readability

Smallest text: 5.6 pt in the participant box of `RecommendationService` (sequence diagram), 6.0 pt in the class diagram, in the DFD level 1 and in the activity diagram, 6.2 to 6.5 pt elsewhere. The diagrams are included at their natural size (`width=\textwidth`, with a height limit and `keepaspectratio`), so these are the printed sizes. They are small but legible in print; the vector PDFs can be enlarged without loss.

## Not produced

The template chapter on requirements also names a *system sequence diagram at analysis level*. It is not among the eleven requested diagrams, so the thesis gives it as a table of system events (Table in Chapter 2) and refers to diagram 3. A twelfth diagram needs your approval.

---
## Revision of 14 Dec 2026 (corrective task)

Regenerated after a visual review: 01 use case (grouped, include/extend re-derived, actor lines no longer cross
use cases), 02 class diagram (replaced by four diagrams 02a vision pipeline, 02b recommendation and layout,
02c 3D room, 02d persistence classes; all with typed attributes and operations), 03 sequence (single header row,
numbered messages, activation bars, loop fragment), 06 package (layered layout, orthogonal dependencies, one unavoidable crossing in each half), 07 architecture
(no connector crosses a box), 08 ERD (relationship lines now attach to the tables). 04 activity received two small fixes.
09-11 (DFD) were reviewed and kept.

Checks run: each script's own layout validation (`layout_validation_output.txt`, all OK), `verify_against_source.py`
and the new `verify_class_diagrams.py` (every drawn class, attribute and operation exists in the source, 29 classes,
0 problems). Smallest text: 5.0 pt (one lifeline header in the sequence diagram), otherwise 5.8-6.5 pt.
Removed as incorrect: 02_class_diagram.*, 02b_class_diagram_services.* (stale), src/d02_class.py.


The state machine diagram (05) was removed from the thesis on 14 Dec 2026 at the author's request; its figure, output and source were deleted.

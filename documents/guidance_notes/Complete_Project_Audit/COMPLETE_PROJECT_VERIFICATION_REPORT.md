# RoomFit — Complete Project Verification Report

**Project:** RoomFit — Augmented Reality Integrated E-Commerce Platform for Furniture (code name SmartRoomMatch)
**Audit date:** 2026-12-14 · **Phase:** 1 (analysis only — nothing in the project was modified)
**Audited tree:** `d:\Desktop\100%\fyp-for-me` (branch `feature/3d-room-layout`, **working tree** — not HEAD) plus `d:\Desktop\100%\docs` and `d:\Desktop\100%\diagrams`

---

## How to read this report (evidence classes)

| Tag | Meaning |
|---|---|
| **[S]** | Static code inspection (file read in this audit) |
| **[H]** | Historical result recorded in an existing document; *not* re-verified |
| **[X]** | Executed during this audit |
| **[NV]** | Not verifiable here (needs external service, live DB, real payment, or timing measurement) |

**Scope limits (honest):**
- **Read line-by-line:** every API router (`backend/app/api/*.py`), `main.py`, `config.py`, `db/models.py`, `db/session.py`, `security/admin_auth.py`, `core/error_handlers.py`, `services/{image_processor,image_validator,recommendation_service,scene_pipeline,safepay,mailer}.py`, and the frontend files for catalogue/search/filter, product detail, cart, navbar cart, checkout, track-order, payment-result, `config.js`, `ordersApi.js`.
- **Inventoried (classes, routes, tests, imports) but not read line-by-line:** the computer-vision and 3D modules (`app/cv/*`, `room_analyser.py`, `room_3d_service.py`, `layout_service.py`, `object_detector.py`, `clip_service.py`, Gemini/Groq/HF clients), `scannerPage.js` (77 KB), `roomViewPage.js`, the three.js components, admin frontend. Their internal algorithms were **not** audited for correctness; they were checked only for wiring and for test coverage.
- **Diagrams:** all 11 original SDD/SRS diagrams were viewed. Of the corrected sets I viewed the PNGs of `new diagrams/class-diagram`, `diagrams/database_erd_final`, `class_diagram_final_models_errors`, `system_architecture_final`, `thesis diagram img/use-case-diagram`, and read the Mermaid source of all 11 `new diagrams/*.mmd`. The remaining PNG copies were compared by file hash only (see §20.3) and not each opened.
- **The database was not queried** (no credentials were read or used). Catalogue size comes from `storage/clip_cache.npz` (293 products) and the stabilization log.
- **No server was started, no scan uploaded, no order or payment made.**

---

## 1. Executive Summary

RoomFit is a working, substantially larger system than the SRS describes. The e-commerce core (catalogue → cart → guest checkout → COD or Safepay → order tracking → admin) and the room-scanner core (upload → CV analysis → CLIP + fit-checked recommendations → 3D room) are present and wired end to end in code. All **341 backend** and **61 frontend** automated tests **passed when executed in this audit** [X].

The main problem is not missing code, it is **documentation drift**. The SRS, SDD and the requirement/design chapters of the thesis still describe a MongoDB + EasyPaisa + registered-user system with favourites and discounts. The code is PostgreSQL + Safepay/COD + guest checkout with no favourites and no discounts. Every original UML diagram (use case, class, sequence, activity, DFDs, package, ERD, state) contradicts the implementation in several places.

| Result | Count |
|---|---|
| SRS use cases | **15** |
| IMPLEMENTED | **9** (UC-02, 03, 04, 07, 09, 10, 11, 13, 15) |
| PARTIALLY IMPLEMENTED | **4** (UC-01, 05, 06, 14) |
| NOT IMPLEMENTED | **2** (UC-08 Favorites, UC-12 Discount) |
| NOT VERIFIABLE (as a whole use case) | **0** (sub-aspects are flagged [NV]) |
| Functional requirements | 12 → 7 implemented, 4 partial, 1 not implemented |
| Test runs in this audit | Backend 341/341 passed; frontend 61/61 passed [X] |

**Five most important findings**
1. **UC-08 Favorites and UC-12 Apply Discount do not exist** anywhere in code (no table, route, UI). Yet they are still in the SRS, thesis, use-case diagram and ERD.
2. **Product-page quantity stepper is dead:** the stepper never reaches the cart (`cart.add` takes no quantity; `ordersApi.js:27` always sends `quantity: 1`). The thesis (Table 3.31) says the quantity "is selected on the product page" — that claim is false. SRS FR-06 "update quantities" is therefore unmet.
3. **Order lookup by phone number returns the customer's email and home address** (`orders.py:247`, `OrderOut`) with no other proof of identity — a privacy exposure.
4. **Payment documentation is stale in three different ways:** SRS/SDD/thesis say EasyPaisa; the last git commit added JazzCash (since deleted, uncommitted); the code now has Safepay + COD, with NayaPay/JazzCash leftovers still in `orders.py`, `admin.py`, `mailer.py`, `models.py`, two JS files and tests.
5. **The Gemini room analysis the SRS calls the heart of UC-05 does not feed the recommender.** `recommendation_service.recommend()` takes no cloud-AI input; ranking uses CLIP + colour/light + measured floor fit. The cloud pipeline output is only returned/drawn. In the local `.env`, Gemini, Groq and Hugging Face keys are **empty**, so that branch is inactive.

---

## 2. Project Structure Overview

| Path | Content |
|---|---|
| `fyp-for-me/backend/app/api/` | 12 routers: products, orders, payments (Safepay), reviews, feedback, events, admin, upload, room3d, layout, classify (+ `featured_router` in reviews) |
| `fyp-for-me/backend/app/services/` | 24 modules (image processing, validators, CLIP recommender, scene pipeline + HF/Groq/Gemini clients, mailer, safepay, 3D room, layout) |
| `fyp-for-me/backend/app/cv/` | metrology, camera pose, free space, depth, scene parse, zones, back wall, floor debug, glb IO |
| `fyp-for-me/backend/app/db/` | `models.py` (6 ORM models), `session.py`, `seed.py` |
| `fyp-for-me/backend/tests/` | 16 test modules, 341 tests |
| `fyp-for-me/frontend/` | 11 HTML pages, 55 JS modules (`assets/js/{api,components,pages,utils}`), 12 CSS, 5 Node test files (61 tests) |
| `docs/` | `SRS 1.2.docx`, `sdd 1.2.docx`, `Thesis_v.1.0.docx`, `Thesis_v1.1_completed_chapters.docx`, `project report/Project Report.docx`, Roman Urdu guide, diagrams, testing evidence |
| `diagrams/` | `_final` set (class ×3, ERD, architecture), guide `.mmd`, `thesis diagram img/` (20 PNGs) |
| `Use_Case_Audit_Report/` | A prior static audit (used as a cross-check only; every claim re-verified here) |

Counts: 2,997 project files excluding `.git`/venv; `backend/storage` holds 2,179 (uploads, processed, models). `docs/dev-notes/` and `docs/guides/` referenced by `CLAUDE.md` **do not exist** in the working tree (deleted in commit `9dfb93c`; only `docs/FINAL_STABILIZATION_PROGRESS.md` remains).

**Git state [S]:** HEAD `9dfb93c "Add JazzCash payment gateway; remove docs folder"`. The working tree has ~60 uncommitted modified files and deletes `backend/app/services/jazzcash.py` and `backend/tests/test_jazzcash.py`. The Safepay implementation exists **only in the uncommitted working tree**.

---

## 3. Technology Stack Verification

| Area | SRS / SDD says | Actual (evidence) | Match |
|---|---|---|---|
| Frontend | HTML5, CSS3, JS ES6+ | Same, no framework; Three.js r160 via CDN (`system_architecture_final.png`) | ✅ |
| Backend | FastAPI | FastAPI 0.115.6 (`requirements.txt`, `main.py`) | ✅ |
| Database | **MongoDB Atlas** (DC-3, OE-4) | **PostgreSQL** via SQLAlchemy 2.0 (`db/session.py:12`, `models.py` uses `ARRAY`, `JSONB`) | ❌ |
| Room analysis | OpenCV + YOLOv8 + ArUco + **Gemini** | OpenCV + **YOLOv8n-seg** (`image_processor.py:109`) + ArUco + SegFormer scene parse + MiDaS depth + CLIP; Gemini/Groq/HF **optional** (`main.py:86-141`) | ⚠️ |
| Recommendation | Compatibility score from room analysis | CLIP similarity blended: style 0.35, colour 0.30, light 0.20, space 0.15, + learned feedback ≤0.20 (`recommendation_service.py:50-58`) | ⚠️ |
| Payment | **EasyPaisa** (OE-6, DC-8) | **Safepay (sandbox) + COD** (`orders.py:29`, `payments.py`) | ❌ |
| Users | Registered user (class `User`, `Users` table) | Guest checkout; no accounts (`models.py` docstring) | ❌ |
| Hosting | Render/Railway/AWS/Azure | Local only; hard-coded `http://127.0.0.1:8000` (`config.js:3`, `admin.py:46`) | ⚠️ |
| Python | 3.11+ | 3.12 venv | ✅ |
| Email | not in SRS | SMTP mailer (`mailer.py`) | ➕ undocumented |
| 3D room / layout editor | not in SRS | Room3DService, LayoutService, Three.js (`api/room3d.py`, `api/layout.py`) | ➕ undocumented |
| Admin dashboard | not in SRS | `api/admin.py`, `admin.html`, `adminPage.js` | ➕ undocumented |

Local `.env` presence check (values not displayed): Safepay API/secret keys **set**, environment `sandbox`; admin password set; SMTP host/from **empty** (email disabled); Gemini/Groq/HF keys **empty**; NayaPay **empty** [S].

---

## 4. Source Code Analysis

### 4.1 Backend wiring (`main.py`)
12 routers included at `main.py:207-218`; static mounts `/uploads`, `/processed`, `/product-images`; `lifespan` builds services each wrapped in try/except (non-fatal). Tables are created with `Base.metadata.create_all` plus hand-written `ALTER TABLE` helpers (`db/seed.py:44-77`); **there is no migration tool** (no Alembic).

### 4.2 Complete API route inventory [S]

| Method & path | Router (line) | Purpose | Use case |
|---|---|---|---|
| GET `/api/products`, `/categories`, `/subcategories`, `/colors`, `/{id}` | `products.py:65-193` | list/search (`q`), filter (`category`,`color`), detail | UC-01/02/03 |
| POST `/api/upload` | `upload.py:253` | scan pipeline | UC-04/05 |
| GET `/api/upload/progress/{id}` | `upload.py:450` | progress bar | UC-04 |
| POST `/api/occlusion` | `upload.py:462` | recut occlusion | 3D |
| GET `/api/room3d/suggest/{id}`, POST `/api/room3d` | `room3d.py:141,160` | 3D room | undocumented |
| POST `/api/layout/auto`, `/recommend`, POST/GET `/api/layout/{id}` | `layout.py:228-311` | arrange/save | undocumented |
| POST `/api/feedback` | `feedback.py:43` | recommendation vote (+1/−1/0) | UC-15 (part) |
| GET/POST `/api/products/{id}/reviews`, GET `/api/reviews/featured` | `reviews.py:116,130,172` | reviews | UC-15 |
| GET `/api/orders/payment-info` | `orders.py:135` | payment options | UC-13 |
| POST `/api/orders` | `orders.py:148` | place order | UC-10/11 |
| GET `/api/orders/by-phone/{phone}` | `orders.py:247` | track | UC-09 |
| POST `/api/payment/safepay/{id}/start`; GET/POST `/return`; GET `/cancel`; POST `/webhook`; GET `/{id}/status` | `payments.py:101,252,279,285,314` | Safepay | UC-13 |
| POST `/api/events` | `events.py:78` | analytics | undocumented |
| POST `/api/classify-furniture` | `classify.py:32` | ResNet18 classifier — **returns 503: weights absent** (`storage/trained_model/` has only `classes.json`) | undocumented |
| `/api/admin/*` (login, stats, orders, order status, order payment, products CRUD, analytics, reviews moderation) | `admin.py` (14 routes) | admin | undocumented |
| GET `/`, `/health` | `main.py:232,236` | health | — |

**There is no route for favourites, coupons/discounts, or receipts.**

### 4.3 Dead, duplicate and stale code [S]
- `services/ai_ensemble.py` and `services/marker_detector.py` — imported nowhere (grep). `marker_detector.MarkerResult` duplicates `aruco_detector.MarkerResult`.
- `app/data/catalog.py` (static 30 % catalogue) — imported only by `tests/test_30_percent.py`; those `TestCatalog` tests validate an obsolete static catalogue, and `TestMarkerDetector` tests the unused detector.
- `/api/classify-furniture` is permanently disabled in this build.
- NayaPay/JazzCash/EasyPaisa remnants: `orders.py:31-34, 51-66, 129, 138-145, 155-169`; `admin.py:104-118, 126-128, 212, 257-283`; `mailer.py:56-63, 101, 220-240`; `models.py:166-173`; `config.py:102-105`; `adminPage.js:33-35,248`; `checkoutPage.js:68-73`; `track-order.html:95`. In `orders.py` the NayaPay branches are **unreachable for new orders** because `_validate_payment` rejects `nayapay` before the model validator runs.
- `CLAUDE.md` says "1 known stale failure" — in this audit the suite had **0 failures**; the note is stale.
- The venv's script paths point to `D:\Desktop\60%\fyp-for-me\...` (created elsewhere, still runs).

---

## 5. Complete Use Case Verification Table

Source: SRS 1.2 §3 (15 use cases). Cross-checked against Thesis v1.1 and Project Report.

| UC | Name | **Status** | One-line basis |
|---|---|---|---|
| UC-01 | View Product Details | **PARTIALLY IMPLEMENTED** | Works, but availability (stock) is not shown on the detail page and the "not found → redirect to catalogue" flow is an error message, not a redirect |
| UC-02 | Search Product | **IMPLEMENTED** | Live client-side search over name/category/type/style/material/colour/tags + backend `q`; "no products" message |
| UC-03 | Filter Products | **IMPLEMENTED** | Category, price, colour, style, material, sort; style/material options depend on catalogue data completeness [NV] |
| UC-04 | Upload Room Image | **IMPLEMENTED** | Validation (type, extension, size, integrity), progress, error codes. Limits differ from SRS (WEBP allowed, 10 MB not 5 MB) |
| UC-05 | Get AI Recommendations | **PARTIALLY IMPLEMENTED** | Recommendations are produced (CLIP + fit), but not by the documented Gemini→recommender flow; cloud AI inactive in this environment; A1 "AI unavailable → error" is replaced by silent degradation |
| UC-06 | Add to Cart | **PARTIALLY IMPLEMENTED** | Add works from card and detail page; no quantity, detail page does not block out-of-stock, cart is browser-only |
| UC-07 | Remove from Cart | **IMPLEMENTED** | Remove button in cart drawer; empty-cart state |
| UC-08 | Manage Favorites | **NOT IMPLEMENTED** | No code, table or route |
| UC-09 | Track Order | **IMPLEMENTED** | By phone number; shows status/payment/items/total. Not an "Order History" list from an account |
| UC-10 | Checkout | **IMPLEMENTED** | 4-step guest checkout; client and server validation |
| UC-11 | Place Order | **IMPLEMENTED** | Server-priced, row-locked stock decrement, persisted |
| UC-12 | Apply Discount | **NOT IMPLEMENTED** | No code, table or route |
| UC-13 | Make Payment | **IMPLEMENTED** (Safepay/COD, per the updated payment decision) | Full Safepay flow with signed + server-side-verified confirmation; live sandbox payment not exercised [NV] |
| UC-14 | Generate Receipt | **PARTIALLY IMPLEMENTED** | No receipt entity/storage/download; on-screen order confirmation + best-effort emails (SMTP unconfigured here) |
| UC-15 | Provide Feedback | **IMPLEMENTED** | Star rating + comment stored and shown; recommendation votes learn. **Purchase precondition not enforced** |

**Totals: 15 use cases — 9 implemented, 4 partial, 2 not implemented, 0 not verifiable.**

---

## 6. Detailed Analysis of Every Use Case

> Format: actors / preconditions / flows → evidence → gaps. "FE" = frontend, "BE" = backend.

### UC-01 View Product Details — PARTIALLY IMPLEMENTED
- **FE:** `frontend/pages/product-detail.html` → `assets/js/pages/productDetailPage.js` `load()` (L32), `renderProduct()` (L76). `api/productsApi.js` `fetchProductById`.
- **BE:** `GET /api/products/{id}` → `products.py:193 get_product` (`_visible()` hides `is_hidden`; 404 otherwise). Model `Product` (`models.py:16`).
- **Shown:** name, images (sibling images guessed from `_01.jpg` naming, `buildGallery` L65), category, price, style/material/colour only when recorded, dimensions (when present), description **generated in the browser** by `describe()` (L239) — there is no description column, source, 3D model link.
- **Gaps vs SRS:** (1) **Availability not displayed** on the detail page (stock appears only on product cards, `productCard.js:49-54`). (2) A1 "Product not found → user is redirected back to catalogue": page prints "Product not found." (L51) and stays. (3) "Finish" swatches (L139-144) and the quantity stepper are decorative.
- **Tests:** none for this route/page. **FR-01 → partial.**

### UC-02 Search Product — IMPLEMENTED
- **FE:** `products.html:247 matchesSearch`, `:267 applyFilters`, 160 ms debounce (L385-391), URL `?q=` kept in sync, navbar search form with `trackSearch`. Words of ≤1 char ignored (L263).
- **BE:** `products.py:142 list_products(q=…)` ANDs terms over name/category/subcategory; `_search_terms` (L182). *The catalogue page filters in the browser over the fully loaded list; the backend `q` is available but the page does not depend on it.*
- **A1:** "Nothing matches …" message (L295-297). SRS "partial keyword matching": yes (`includes`/`LIKE %term%`).
- **Tests:** none. PER-2 (3 s) not measured [NV]. Thesis Table 3.31 still says "Planned" — **stale**.

### UC-03 Filter Products — IMPLEMENTED
- **FE:** `products.html` radios (category), slider (price, cap derived from data), colour dots, style/material radios (hidden when no values: L494), sort. Filters combine (`applyFilters`). Clear button.
- **BE:** `GET /api/products?category&color`, `/colors`, `/subcategories`.
- **Caveat:** `Product.material`/`style` are nullable and "the original catalogue never did" record them (`models.py:41-46`); the filters appear only if data exists. Catalogue content not queried [NV]. Thesis Table 3.31 "Material and style filters planned" is **stale**.

### UC-04 Upload Room Image — IMPLEMENTED
- **FE:** `scanner.html` + `scannerPage.js` (client-side pre-check, progress poll `uploadApi.js`, `scanProgress.js`).
- **BE:** `POST /api/upload` (`upload.py:253`) → `ImageProcessor.process` → `ImageValidator.validate` (content-type, extension, size, empty, PIL verify): `image_validator.py:26-74`. Typed errors → `core/error_handlers.py`.
- **Deviations from SRS FR-02:** formats JPEG/PNG/**WEBP** (`config.py:37`), limit **10 MB** (`config.py:36`) vs 5 MB (PER-5). Thesis Table 3.30 already records this.
- **Tests [X]:** `test_30_percent.py::TestImageValidator` (9), `test_scan_progress.py` (11), `test_room_size_filter.py` (11) all passed.
- **[NV]:** a real end-to-end upload; see conflicting timing evidence in §19.

### UC-05 Get AI Recommendations — PARTIALLY IMPLEMENTED
- **Flow in code (`image_processor.py:125-640`):** validate → ArUco (`aruco_detector`) → YOLOv8-seg (`object_detector`) → `RoomAnalyser` (OpenCV floor/walls/zones) → optional `ScenePipeline` (HF→Groq∥Gemini, 20 s budget each, `scene_pipeline.py:52`) → SegFormer parse → `FloorMetrology` → camera pose → free-space → `room_style` → `RecommendationService.recommend` (L459) → `annotate_fit` → `_diversify_recommendations` (top 6) → depth/occlusion.
- **Matches SRS:** OpenCV preprocessing, YOLOv8 detection, ArUco detection are real and used.
- **Does not match:** the **Gemini result is not input to the recommender** (`recommend()` signature has no scene arguments). Cloud steps only populate `scene_analysis.step1-3/items`. `.env` has no Gemini/Groq/HF keys → `scene_pipeline = None` (`main.py:132`). A1 "AI service unavailable → error message": there is no such error; failures degrade silently (`image_processor.py:244-248`).
- **Hard filters:** category, subcategory, price, colour, shopper-stated room size; stock > 0; hidden excluded (`recommendation_service.py:366-410`). Measured (marker) scale can remove oversize items; estimated scale only ranks.
- **Tests [X]:** `test_zone_fit` 29, `test_free_space` 24, `test_camera_pose` 47, `test_room_3d` 28, `test_grouped_layout` 20, etc. — all pass. No test exercises `RecommendationService.recommend` ranking or the CLIP model.
- **NFR:** USE-3 / PER-6 / PER-7 (15 s / 5 s) — historical numbers conflict (§19) [NV].

### UC-06 Add to Cart — PARTIALLY IMPLEMENTED
- **FE:** `components/cart.js:35 cart.add` (localStorage key `srm_cart`; **ignores duplicates**, no quantity field). `productCard.js:149` blocks out-of-stock adds. `productDetailPage.js:335 addToCart` **does not check stock** and does not pass the stepper value.
- **BE:** none (no cart API/table). SDD `Cart` class (cartId, quantities, `calculateTotal`, `updateQuantity`, `clearCart`) is not implemented as such.
- **Gaps:** quantity (FR-06 "update quantities"), stock check on detail page (A1 only on cards; server catches it at order time with HTTP 409, `orders.py:195-203`), cart not persisted server-side (acceptable under guest design, but contradicts SDD).
- **Tests:** none for cart.js.

### UC-07 Remove from Cart — IMPLEMENTED
- `navbar.js:322` remove button → `cart.remove(id)` (`cart.js:49`, ids normalised with `String()`), `renderCart()` re-renders with empty state (L298-310). A1 "cart already empty" → empty-state message. Totals recomputed (L331).

### UC-08 Manage Favorites — NOT IMPLEMENTED
- `grep -i "favou?rite|wishlist"` over backend+frontend code → **0 hits**. No model, route, component. Appears only in SRS/thesis/use-case diagram/ERD-original/Thesis Table 3.31 ("Planned").

### UC-09 Track Order — IMPLEMENTED (with deviations)
- **FE:** `track-order.html` → `fetchOrdersByPhone` → cards with status badge, payment text, items, total, "Pay now" link for unpaid Safepay (L95).
- **BE:** `orders.py:247 get_orders_by_phone` (digits normalised, ≥10, newest first) and calls `reconcile_safepay` (asks Safepay for waiting payments).
- **Lifecycle:** `admin.py:51 TRANSITIONS` pending→confirmed→shipped→delivered / cancelled; email on each (`mailer.send_status_update`). SRS "Order Not Found" → "No orders found" (L85).
- **Deviation:** no login/history list; lookup key is a phone number. **Security: `OrderOut` includes `customer_email` and `shipping_address`** → anyone who guesses a number sees them (also listed as accepted risk in `FINAL_STABILIZATION_PROGRESS.md`).
- **Tests:** none for this route.

### UC-10 Checkout — IMPLEMENTED
- `checkoutPage.js`: steps Cart → Delivery → Payment → Confirm (L36-41); `FIELDS` validation (L44-65); `canPlaceOrder` (L130); server-error mapping back to the field (L447-459). Empty cart blocked (L97-109). Server re-validates (`orders.py:42-98`: name ≥2, email, phone ≥10 digits, address ≥10).
- Order summary total is a **client-side display** (`Σ price`), the authoritative total is server-side.
- No discount step (see UC-12).

### UC-11 Place Order — IMPLEMENTED
- `orders.py:148 create_order`: items aggregated per product, **`with_for_update()` row lock**, hidden/stock checks (404/409), stock decremented in the same transaction, price from DB, `Order(... status="pending", payment_status="cod"|"awaiting")`, commit, then best-effort email. Cancelling restores stock (`admin.py:226-239`).
- Persistence: table `orders` (`models.py:159`), items snapshot in JSONB.
- **Tests:** only `test_safepay.py::test_only_cod_and_safepay_are_accepted_for_new_orders`. No test for stock locking, totals, validation, or COD order creation [gap].

### UC-12 Apply Discount — NOT IMPLEMENTED
- `grep coupon|discount|promo` → only unrelated CSS "promo" (scanner promotion banner). No input in checkout, no endpoint, no model, `total += product.price * qty` only (`orders.py:213`).

### UC-13 Make Payment — IMPLEMENTED (Safepay / COD)
See §18 for the full verification. Summary: `POST /api/orders` (method `safepay`) → `POST /api/payment/safepay/{id}/start` → redirect to Safepay → `/return` (HMAC-SHA256 signature) → server fetches tracker from Safepay and checks merchant key, currency, amount, state `TRACKER_ENDED`, transaction signature → `payment_status="paid"`. Failure/cancel keep the order held and allow retry.
- **Not verified live [NV].** The SRS text (EasyPaisa) is outdated, not the code.

### UC-14 Generate Receipt — PARTIALLY IMPLEMENTED
- **Exists:** on-screen "Order #N placed/paid" with total, payment, address (`checkoutPage.js:508-539`); order confirmation email (`mailer.py:127`); "payment received" email with Safepay reference (`mailer.py:208-231`).
- **Missing vs SRS:** a *receipt* generated **after payment verification**, **stored** and associated with the order (FR-12): no receipt table/PDF/endpoint; emails are best-effort and **disabled in this environment** (SMTP host/from empty); `payment-result.html` shows no receipt details. Actor in SRS is "System".

### UC-15 Provide Feedback — IMPLEMENTED (with deviations)
- **FE:** `components/reviews.js` (`initReviews`, product page), `feedbackBar.js` (recommendation good/bad votes).
- **BE:** `reviews.py:130 add_review` (rating 1–5, author 2–60, comment ≤1000, **3/hour per IP**, duplicate comment 409, admin hide/delete) → table `reviews`; `feedback.py:43 post_feedback` → table `feedback` (vote ±1, room CLIP embedding; feeds `RecommendationService._feedback_scores`).
- **Deviations:** SRS precondition "User has completed a purchase" is **not enforced** (public endpoint); A1 "empty review" — a rating alone is accepted. Rate limiter is in-memory per process.
- **Tests:** none for reviews/feedback endpoints.

### Additional (undocumented) use cases found in code
| ID | Capability | Evidence |
|---|---|---|
| X-01 | 3D room reconstruction and furniture arrangement | `api/room3d.py`, `api/layout.py`, `room_3d_service.py`, `layout_service.py` |
| X-02 | Recommendation vote that retrains ranking | `feedback.py`, `recommendation_service.py:128` |
| X-03 | Admin: manage products/stock/visibility | `admin.py:331-449` |
| X-04 | Admin: manage orders + payment gate | `admin.py:173-250` |
| X-05 | Admin: moderate reviews | `admin.py:600-634` |
| X-06 | Admin analytics (views, clicks, searches, referrers) | `admin.py:491`, `events.py` |
| X-07 | Order status e-mails | `mailer.py:158` |
| X-08 | Resume payment for a held order | `checkoutPage.js:88-92`, `track-order.html:95` |
| X-09 | Scan progress reporting | `upload.py:450`, `scan_progress.py` |

---

## 7. Functional Requirements Verification

| FR | Description (SRS) | Use case | FE | BE | DB | Evidence | **Status** | Discrepancy |
|---|---|---|---|---|---|---|---|---|
| FR-01 | Catalog & product details incl. availability; only available products shown | UC-01 | `productDetailPage.js` | `products.py:193` | `products` | [S] | **Partial** | availability not on detail page; out-of-stock products are shown (badge) not hidden; "dependencies: MongoDB" wrong |
| FR-02 | Upload JPG/JPEG/PNG, validate | UC-04 | `scannerPage.js` | `upload.py`, `image_validator.py` | files | [S][X] | **Implemented** | WEBP allowed; 10 MB |
| FR-03 | OpenCV + YOLOv8 + ArUco + Gemini → recommendations | UC-05 | scanner results | `image_processor.py`, `recommendation_service.py` | `products`, `feedback` | [S][X] | **Partial** | Gemini optional, not used by recommender; CLIP-based |
| FR-04 | Search, partial match | UC-02 | `products.html` | `products.py:142` | `products` | [S] | **Implemented** | no tests |
| FR-05 | Filter category/material/style/colour/price, combinable | UC-03 | `products.html` | `products.py` | `products` | [S] | **Implemented** | material/style data-dependent |
| FR-06 | Add, remove, **update quantities**, summary; totals auto | UC-06/07 | `cart.js`, `navbar.js` | — | localStorage | [S] | **Partial** | no quantity update |
| FR-07 | Favourites; no duplicates | UC-08 | — | — | — | [S] | **Not implemented** | |
| FR-08 | Order status and history | UC-09 | `track-order.html` | `orders.py:247` | `orders` | [S] | **Implemented** | phone-keyed; history by phone |
| FR-09 | Checkout: review, shipping, validate | UC-10 | `checkoutPage.js` | `orders.py:42` | — | [S] | **Implemented** | |
| FR-10 | Create order after validated checkout | UC-11 | `ordersApi.js` | `orders.py:148` | `orders` | [S] | **Implemented** | |
| FR-11 | Pay via gateway; status updated only after gateway confirmation | UC-13 | `checkoutPage.js`, `payment-result.html` | `payments.py`, `services/safepay.py` | `orders.payment_*` | [S][X-fake gateway] | **Implemented** | provider = Safepay, not EasyPaisa; live [NV] |
| FR-12 | Digital receipt after verified payment, stored | UC-14 | confirmation view | `mailer.py` | none | [S] | **Partial** | no stored receipt |

**Totals:** 7 implemented, 4 partial, 1 not implemented (12).

**Documented-but-absent:** favourites, discounts, EasyPaisa, MongoDB, user accounts, Cart/CartItem/OrderItem/Payment/Discount/User/RoomImage/Recommendation tables, `TrackOrder`/`Category` entities.
**Present-but-undocumented in SRS:** 3D room + layout editor, reviews moderation, admin dashboard, analytics, order-status emails, Safepay/COD, stock management, ratings aggregation, recommendation votes.

---

## 8. Non-Functional Requirements Verification

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| USE-1 | Search from any page with navbar | `navbar.js` search form (`~L270-282`) [S] | Met (static) |
| USE-2 | Filter in ≤5 interactions | filters are single clicks [S] | Met (static) |
| USE-3 | Recommendations within 15 s | thesis Table 6.3: 1.8–4.4 s [H]; `testing-evidence/system-testing/api-upload.txt` (12 Dec) shows curl **timed out at 300 s** [H] — conflicting | **NV** |
| USE-4 | Clear validation messages (image, shipping, payment) | typed errors + field errors [S]; payment entry is on Safepay's page | Met (static) |
| USE-5 | Add to cart in one interaction | [S] | Met |
| USE-6 | Add/remove favourites in one interaction | feature absent | **Not met** |
| USE-7 | Responsive UI | thesis Table 6.2 Playwright 320–1400 px [H]; not re-run | Claimed [H] |
| USE-8 | Clear order status | [S] | Met |
| USE-9 | Guided checkout sections | 4 steps [S] | Met |
| USE-10 | Show detected room characteristics with recommendations | `room_space`, `room_style`, fit labels in response [S] | Met (static) |
| PER-1 | 95 % pages in 4 s | not measured | NV |
| PER-2 | Search ≤3 s | client-side, in-memory; not measured | NV (likely met) |
| PER-3 | Filters ≤3 s | same | NV |
| PER-4 | API ≤2 s excl. AI/payment | not measured | NV |
| PER-5 | 5 MB upload+validate ≤5 s | limit is 10 MB; not measured | NV |
| PER-6 | Analysis ≤15 s | conflicting [H] | NV |
| PER-7 | Recs ≤5 s after analysis | not measured | NV |
| PER-8 | Cart ops ≤2 s | localStorage, instant | Met (static) |
| PER-9 | Order record ≤10 s after payment confirmation | `_confirm` is synchronous; not measured | NV |
| PER-10 | 100 concurrent users | **no load test** (`FINAL_STABILIZATION_PROGRESS.md` "Not run: load tests"); scans are serialized by `_SCAN_LOCK` (`upload.py:295`) so only one scan runs at a time | **At risk** |

Security/reliability NFRs are not specified in the SRS (only usability and performance tables exist). Observed security measures: admin HMAC token + login throttle (`admin_auth.py`), review rate limit, Safepay signature checks, escaped HTML output (`esc()`), server-side pricing.

---

## 9. Class-by-Class Verification

### 9.1 Persistent classes (attribute-level verification, ORM vs. SDD data dictionary)

| SDD class | Code | Verdict |
|---|---|---|
| **Product** (productId String, name, description, category, material, color, price Double, imageUrl; `getDetails()`, `updateStock()`) | `models.Product` (`models.py:16`): `id` Integer, **no `description`**, plus `subcategory, tags, width/depth/height_cm, dims_source, model_url, color_hex, source, license, stock, is_hidden, created_at`. No methods (anemic ORM). | ⚠️ type/name differ, 13 undocumented columns, methods don't exist |
| **Category** (`categoryId`, `categoryName`, `getProducts()`) | none — `category`/`subcategory` are strings on `Product` | ❌ |
| **RoomImage** (imageId, imagePath, uploadDate, status; upload/validate/preprocess/detect/analyze) | no table; behaviour lives in `ImageProcessor`/`ImageValidator`/`ArucoDetector`/`ObjectDetector`/`RoomAnalyser`; images are files `{upload_id}_original.*` | ❌ as entity; behaviour ✅ |
| **DetectionResult** (walls, floors, windows, doors, existingFurniture, emptySpaces) | a dict (`scene_analysis`), `RoomRegions` dataclass (`room_analyser.py:75`), `zones` | ⚠️ not a class/table |
| **Recommendation** (recommendationId, roomStyle, dominantColor, Confidence; `generateRecommendation()`, `rankProducts()`) | no persistence; `RecommendationService.recommend()`; `RoomStyle` dataclass (`room_style.py:51`) | ⚠️ |
| **Cart** (cartId, products, quantities, totalAmount; add/remove/updateQuantity/calculateTotal/clearCart) | JS object `cart` in `cart.js`: `items`, `add`, `remove`, `has`, `clear` — no quantities/total method | ⚠️ |
| **Order** (orderId, orderDate, products, totalAmount, status; `placeOrder()`, `updateStatus()`, `cancelOrder()`) | `models.Order` (`models.py:159`): `id`, `created_at`, `items` JSONB, `total_amount`, `status`, + customer_*, `payment_method/status/reference`, `shipping_address`. Operations are route functions: `orders.create_order`, `admin.update_status` (cancel restores stock) | ⚠️ |
| **Payment** (paymentId, amount, paymentStatus, transactionId; `processPayment()`, `verifyPayment()`) | no class/table; columns on `Order` (`payment_status`, `payment_reference` = Safepay tracker); functions `payments.start_safepay`, `_confirm`, `services/safepay.payment_problem` | ⚠️ |
| **Feedback** (feedbackId, rating, comment; `submitFeedback()`) | **two** models: `Review` (author, rating, comment, is_hidden, client) and `Feedback` (upload_id, product_id, vote, room_embedding) | ⚠️ SDD conflates them |
| **GeminiService** (`analyzeImage(RoomImage)`) | `GeminiService.refine_scene(image, step1, step2, w, h)`; plus `GroqService.plan_zones`, `HuggingFaceService.detect_scene` | ⚠️ different method |
| **User** (UserID, Name, Email, Phone, Address, browse/upload/…) | none | ❌ |
| **TrackOrder** (trackingID, currentStatus, estimateDelivery) | none — `Order.status` | ❌ |
| *(not in SDD)* `Review`, `Event`, `RoomLayout` | exist (`models.py:65,91,141`) | ➕ |

### 9.2 Backend classes inventory (74 non-schema classes enumerated by grep, all confirmed to exist)
- **ORM (6):** Product, Event, Review, Feedback, RoomLayout, Order — all used. FK constraints: **none declared**; `product_id` columns are logical references (matches `diagrams/database_erd_final.png`).
- **Exceptions (14):** `AppError` → `ValidationError` → {UnsupportedFileType, FileTooLarge, ImageQuality, InvalidRoomDimensions, InvalidCorners, InvalidZone×2}; `NotFoundError` → `UploadNotFoundError`; `StorageError`; `ImageProcessingError`; `GatewayError(Exception)`. All registered via `register_error_handlers`.
- **Services (37):** `ImageProcessor` (composition of validator, aruco, scene pipeline, recommender, metrology — injected, `main.py:153`), `ImageValidator`, `ArucoDetector`/`MarkerResult`, `ObjectDetector`/`DetectedObject`/`ObjectDetectionResult`, `RoomAnalyser`/`RegionBox`/`RoomRegions`, `ScenePipeline`, `GeminiService`, `GroqService`, `HuggingFaceService`, `ClipService`, `RecommendationService`, `FurnitureClassifierService` (disabled), `Room3DService`/`RoomCamera`/`CornerSuggestion`/`Room3DResult`, `LayoutService` + 6 dataclasses, `ScanProgress`, `SceneCache`/`SceneEntry`, `RoomStyle`. **Unused:** `AIEnsemble`/`EnsembleResult`, `MarkerDetector`/duplicate `MarkerResult`.
- **CV (13):** `FloorMetrology` + 5 dataclasses, `CameraPose`/`CameraPoseEstimator`, `DepthEstimator`, `FreeSpace`, `SceneParser`, `GridRect`, `BackWall`.
- **Config/data (4):** `Settings`; `data.catalog.Product` (duplicate, test-only), `ProductColour`, `FurnitureType`.
- **Pydantic schemas (~65)** across routers; frontend: one JS class `ApiError` (`apiClient.js`).
- Name clash: three different classes named `Product` (ORM, `data/catalog.py`, `layout_service.py`) and two named `PlacementOut`/`InvalidZoneError`/`MarkerResult`.
- Not checked line-by-line: attribute/method signatures of CV and 3D classes (see scope limits).

---

## 10. Class Diagram Verification

| Diagram | Verdict | Findings |
|---|---|---|
| **SDD Fig 4.1** (User, Order, RoomImage, Recommendation, FeedBack, TrackOrder, Payment, Cart, Product) | ❌ stale | `User`, `TrackOrder`, `Cart` (server), `Payment`, `RoomImage`, `Recommendation` classes do not exist; Order→Payment/TrackOrder **composition** has no code counterpart; `String` ids vs `Integer`; `Cart-Product` aggregation 1..* has no persistence; `ProductId String`; method names mis-spelled (`sumbitFeedback`, `genrateRecommendation`, `Lenght`) |
| **`docs/project report/new diagrams/class-diagram.png`** (6 ORM + 4 services) | ⚠️ partially wrong | The **.mmd source** and the **PNG differ**. PNG draws nonsensical relations: `Order —returns→ Room3DService`, `Review —records→ LayoutService`, `Product —uses→ Room3DService`; "Feedback" floats unconnected; empty method compartments on ORM classes. The `.mmd` has `Product --> Review/Feedback/Event` as if FK/composition (code: no FK). `ImageProcessor --> Room3DService` is **not** in code (`room_3d_service` is separate; it is not called from `ImageProcessor`). |
| **`diagrams/class_diagram_final_models_errors.png`** | ✅ accurate | All 6 ORM models' columns/nullability match `models.py` (verified column by column); error hierarchy matches `core/exceptions.py`; `GatewayError`, `ApiError`, `Settings` correct. Minor: `Settings` not detailed. |
| `class_diagram_final.png`, `class_diagram_final_room3d_layout.png` | not individually opened; built from `ImageProcessor.__init__` per `FINAL_STABILIZATION_PROGRESS.md` | NV (not re-checked) |
| `thesis diagram img/class-diagram.png` and `docs/project report/diagrams/class-diagram.png` | ❌ stale (project-report copy 1380×773 = the original SDD style; hashes differ from `new diagrams/`) | |

Verification of `new diagrams/class-diagram.mmd` specifics: `Product` lists 8 attributes (missing `stock`, `is_hidden`, `color`, …: incomplete not incorrect); `Order` lacks `payment_status`, `shipping_address`, `status`, `created_at`; `Event`, `RoomLayout` fine.

---

## 11. Use Case Diagram Verification

| Diagram | Findings |
|---|---|
| **SRS Fig 3.1** (and identical copies in `docs/project report/diagrams/` and `thesis diagram img/use-case-diagram.png`; the latter is a **down-scaled copy of the same stale image**) | Generic actor **"Actor1"** (should be Customer; System actor needed for UC-14 and Administrator missing). Typos "Serach", "Rceipt". **Wrong UML:** `<<extend>>`/`<<include>>` arrows reversed (extend/include point from the *extending/base* use case per UML: here "Add to Cart ⇢ Remove from Cart" drawn as base→extension); `Search —extend→ Filter`, `Add to Cart —extend→ Remove from Cart`, `Make Payment —extend→ Generate Receipt`, `Place Order —include→ Track Order` (track order is not part of placing an order), `Place Order —extend→ Discount` (SRS says discount is at checkout). `Upload Room Image <<include>> AI Recommendation` arrow drawn from AI Recommendation to Upload. **Missing links:** Checkout → Place Order → Make Payment sequencing. Includes UC-08 and UC-12 which are **not implemented**. Missing implemented capabilities: 3D room/layout, reviews moderation, admin. No UC identifiers. |
| **`new diagrams/use-case-diagram.mmd/png`** | Matches the code: Customer + Administrator, 9+3 use cases, no favourites/discount. Weak as UML (flowchart syntax, no system boundary despite the review report claiming one, no include/extend). Does not mark Apply Discount/Favourites as "not implemented" — acceptable since removed. Omits "Generate Receipt/Make Payment" distinct use cases (merged into Checkout and Place Order). |

---

## 12. Sequence Diagram Verification

**SDD Fig 4.2 (original)** compared with real flows:

| Segment | Diagram says | Code does | Verdict |
|---|---|---|---|
| Browse | Web Interface → Product Module → MongoDB | `fetch(GET /api/products)` → `products.list_products` → PostgreSQL | ⚠️ names/DB |
| Upload | Web Interface → AI Analysis Module → Recommendation Engine → MongoDB | `POST /api/upload` → `ImageProcessor.process` → `RecommendationService.recommend` → PostgreSQL, CLIP, YOLO, CV | ⚠️ |
| Cart | Web Interface → Shopping Cart Module → **MongoDB** "Update Shopping Cart" | `cart.add` → **localStorage**, no server call | ❌ |
| Checkout | Order Management Module retrieves **cart details from DB**, then confirm | cart sent in the `POST /api/orders` body (product ids + qty); server re-prices | ❌ |
| Payment | Payment Module → **EasyPaisa**; **order stored only after payment success**; alt fragment fail | Order is created **first** (`pending`, stock held); payment afterwards (Safepay hosted checkout → signed return → server verification); failure leaves order held for retry | ❌ order-of-operations reversed |
| Feedback | "Order Management Module" stores feedback in MongoDB | `POST /api/products/{id}/reviews` (reviews router) → `reviews` table; no purchase check | ❌ |
| Missing | — | Safepay start/return/cancel/webhook, email, reconcile, scan progress polling, 3D room/layout calls | missing |

**`new diagrams/sequence-diagram.mmd`:** accurate for the scan flow (`/api/upload` → `ImageProcessor.process` → `RecommendationService` → PostgreSQL) but covers only that one flow; `IP->>IP: validate, detect, map room` is a compressed self-call (acceptable).
`diagrams/guide_upload_sequence.mmd`, `guide_zone_fit_sequence.mmd` exist (not verified in detail).

---

## 13. Activity Diagram Verification

**SDD Fig 3.2 (original):** vs code —
- "Detect Floor / Walls / Windows / Objects / Empty Space" drawn as a **parallel fork**; in code these are **sequential** (`image_processor.py` steps 4-10) and the YOLO output is an input to the room analyser.
- "Process Payment (EasyPaisa)", then "Create Order, Store Order" **after** success — actual: order created before payment.
- "Retry Payment" loop: ✅ exists (Safepay `start` reuses/creates tracker).
- "Submit Feedback" always after Track Order: actual feedback is available on any product page.
- COD path missing; "Review shopping cart" ok; "Enter shipping" ok.
**`new diagrams/activity-diagram.mmd`:** matches the scanner flow (valid? → process → detect → rank/fit → 3D → add to cart?) and **ends without a checkout/payment branch** (the node "Update Cart and Checkout" has no further flow); decision "Photo Valid?" precedes "Validate and Process Image" (both validate) — redundant but not wrong.

---

## 14. Database and ER Diagram Verification

### 14.1 Models vs diagrams

| Table (code) | Columns verified [S] | In `database_erd_final.png` | In SDD ERD (Fig 3.11) | In `new diagrams` ERD |
|---|---|---|---|---|
| `products` (21 columns) | ✅ | ✅ exact match | ❌ (productId String, material, stock, imageUrl; no dims, `is_hidden`, `model_url`…) | ⚠️ 6 cols |
| `orders` (11) | ✅ | ✅ exact | ❌ orderDate; `OrderItem`, `Payment` tables don't exist | ⚠️ 5 cols |
| `reviews` (8) | ✅ | ✅ | ❌ (`Feedback` with `feedbackDate`) | ⚠️ |
| `feedback` (6) | ✅ | ✅ | ❌ | ⚠️ |
| `events` (7) | ✅ | ✅ | ❌ absent | ✅ |
| `room_layouts` (4, `upload_id` unique) | ✅ | ✅ | ❌ absent | ✅ |
| User, RoomImage, Recommendation, Cart, CartItem, OrderItem, Payment, Discount | **do not exist** | correctly absent | ❌ present | correctly absent |

### 14.2 Constraint review
- PKs: all `id SERIAL`. **No foreign keys anywhere** (`models.py`); logical refs `reviews/feedback/events.product_id`. `orders.items` JSONB snapshot; deleting a product does not break history (`admin.py:443`).
- Nullability/defaults match: `orders.payment_status` NOT NULL default `unpaid`, `status` default `pending`; `products.stock` NOT NULL default 0 `server_default`, `is_hidden` default false.
- Indexes: `products.category/subcategory/color`, `reviews.product_id/client/created_at`, `feedback.upload_id/product_id/created_at`, `events.*`, `orders.payment_reference`.
- Weaknesses: `Order.payment_method` comment says "cod or nayapay" (`models.py:166`, stale); no CHECK constraints (rating 1–5 enforced only in Pydantic; `vote` ±1; `status` strings); `orders.customer_phone` not indexed although it is the lookup key for tracking (`orders.py:254`) → table scan; no DB-level uniqueness on `payment_reference` (only application check, and that check is dead code now); schema evolution by manual `ALTER TABLE` helpers (`seed.py`).
- Persistence verified by code path for: order insert + stock decrement (single transaction, `orders.py:180-231`), payment status update (`payments.py:207-208`), review insert, feedback upsert/delete, layout save. **Not verified against a live DB** [NV].

---

## 15. API and Backend Verification

- Layering: routers → services → ORM; DI via `Depends`/`dependency_overrides` (`main.py:179-182`).
- Validation: Pydantic v2 (names, `EmailStr`, phone normalisation, ranges on room dimensions `1.5–20 m`, `2–6 m`), image validator, `Literal` constraints.
- Errors: `AppError` → JSON `{error:{code,message,details}}` (`error_handlers.py`); generic 500 handler; HTTP 409 for stock changes; 429 for throttles; 503 for unconfigured admin/Safepay.
- Authorization: public store; `/api/admin/*` behind HMAC bearer (`require_admin`); **no auth on anything else** (events, reviews, feedback, order lookup by phone).
- Concurrency: row locks on orders (`with_for_update`); scans serialized (`_SCAN_LOCK`).
- Observability: rotating file log; personal data minimised (names/phones/emails masked, `orders.py:235`, `mailer._masked`).
- Findings: `GET /by-phone` and admin `GET /orders` perform **outbound Safepay HTTP calls** (reconcile ≤10 orders × 6 s timeout = up to 60 s page latency) from a read endpoint; `start_safepay` holds a `FOR UPDATE` lock across external HTTP calls; `refresh_occlusion` correct; `reviews._product_or_404` does not hide reviews on hidden products.

---

## 16. Frontend and Backend Integration Verification

Traced flows (route constants in `frontend/config.js:5-39`):

| Flow | FE call → BE route → persistence | Connected? |
|---|---|---|
| Catalogue | `productsApi.fetchProducts` → `GET /api/products` → `products` | ✅ |
| Product page | `fetchProductById` → `GET /api/products/{id}`; reviews → `GET/POST /api/products/{id}/reviews` | ✅ |
| Cart | localStorage only | ✅ (by design) |
| Checkout/COD | `placeOrder` → `POST /api/orders` → `orders` (+stock) → `showPlaced` | ✅ |
| Checkout/Safepay | `placeOrder` → `startSafepay` → `window.location.assign(checkout_url)` → Safepay → `GET /api/payment/safepay/return` → 303 to `pages/payment-result.html` | ✅ in code |
| Track | `fetchOrdersByPhone` → `GET /api/orders/by-phone/{phone}` | ✅ |
| Scan | `uploadApi` → `POST /api/upload` + `GET /api/upload/progress/{id}` | ✅ |
| 3D room | `room3dApi.js` → `/api/room3d/suggest`, `/api/room3d`; `layout` routes | ✅ (not deeply audited) |
| Recommendation vote | `feedbackBar.js` → `POST /api/feedback` | ✅ |
| Admin | `adminApi.js` → `/api/admin/*` | ✅ |
| `fetchSafepayStatus` | defined in `ordersApi.js:44`, route constant exists | **defined but not called by any page** (grep) |
| Quantity | stepper → nowhere | ❌ broken integration |
| Cart price | client-side `Σ price` vs server `Σ price×qty` | consistent only because qty = 1 |

---

## 17. AI and Image Processing Verification

| Stage | Module | Status |
|---|---|---|
| Validation | `ImageValidator` | ✅ tested (9) |
| Resize to ≤1280 px, decode | `ImageProcessor.process` | ✅ [S] |
| ArUco markers | `ArucoDetector` (4×4 dict) | ✅ wired; tested only via unused-class tests (`TestMarkerDetector` tests the **unused** `MarkerDetector`) — `ArucoDetector` has no direct unit test |
| YOLOv8-seg | `ObjectDetector(model_name="yolov8n-seg.pt")`; weights present (`backend/yolov8n-seg.pt`) | ✅ wired; no unit test of detection |
| Room analysis (floor/walls/windows/doors/zones) | `RoomAnalyser` | ✅ `test_30_percent`, `test_room_analyser_glazing`, `test_zones` |
| Scene parse (SegFormer), depth (MiDaS) | `cv/scene_parse.py`, `cv/depth.py` | wired, lazy-loaded, non-fatal; weights downloaded at first use [NV offline] |
| Metrology / pose / free space | `FloorMetrology`, `CameraPoseEstimator`, `free_space` | ✅ heavily tested (47 + 24 + 29 …) |
| Cloud scene pipeline | `ScenePipeline` HF→(Groq∥Gemini) | wired, **inactive** (no keys); returns degraded results by design |
| Recommendation | CLIP (`open-clip-torch`) embeddings cached in `storage/clip_cache.npz` (293 products, version 2) + colour/light/space scoring + feedback learning | ✅ wired; logic not unit-tested |
| 3D room | `Room3DService`, Three.js | ✅ `test_room_3d` 28 |
| Furniture classifier | `FurnitureClassifierService` | **disabled** (weights absent) |

No AR (live camera) exists; the product is photo-based 3D visualization (confirmed by `diagram-review-report.md` and code). The project title still says "Augmented Reality".

---

## 18. Safepay and COD Payment Verification

### 18.1 Safepay flow (as implemented)

| Aspect | Implementation | Evidence |
|---|---|---|
| Checkout integration | Radio option "Safepay" enabled only if `GET /api/orders/payment-info` says `safepay: true` (both keys set) | `checkoutPage.js:114-122, 237-247`; `orders.py:135-145`; `payments.py:43` |
| Order first | `POST /api/orders` with `payment_method="safepay"` → `payment_status="awaiting"`, stock held, amount fixed by DB | `orders.py:153, 223` |
| Payment session creation | `POST /api/payment/safepay/{id}/start` locks the order, rejects non-Safepay / non-pending, reuses an unpaid tracker, else `create_tracker` → `POST {api}/order/v1/init` with `amount, client, currency=PKR, environment`; stores `token` in `orders.payment_reference` | `payments.py:101-162`, `safepay.py:51-53` |
| Redirect | `safepay.checkout_url` → `{checkout}/pay?beacon=…&order_id=ORDER{n}&redirect_url&cancel_url&webhooks` | `safepay.py:56-68` |
| Response handling | `GET|POST /return`: verify `sig = HMAC-SHA256(tracker, secret)` (`verify_signature`), find order by tracker (row lock), `_confirm` | `payments.py:252-276` |
| Server-side verification | `_confirm` fetches tracker from Safepay (`GET order/v1/{tracker}`) and `payment_problem` checks merchant key, currency PKR, amount (±0.005), state `TRACKER_ENDED`, transaction tracker/signature/amount/currency | `payments.py:167-213`, `safepay.py:101-159` |
| Callback / webhook | `POST /webhook` verifies `X-SFPY-SIGNATURE` (HMAC-SHA512 over compact JSON) — **404 unless `SAFEPAY_WEBHOOK_SECRET` set**; needs a public HTTPS URL, so effectively **off locally** | `payments.py:285-304`, `config.py:115` |
| Missed callbacks | `reconcile()` asks Safepay for up to 10 waiting orders when admin list, by-phone lookup or status endpoint loads | `payments.py:222-241` |
| Status | `GET /{id}/status` | `payments.py:314` |
| Failure | failed/forged → `rejected` (failed state) or unchanged (unsigned); user redirected to `payment-result?status=failed`; "Pay now" retry link → `checkout.html?pay=<id>` | `payments.py:197-203`, `payment-result.html:113-114` |
| Cancellation | `GET /cancel` changes nothing; order stays held | `payments.py:279-282` |
| Gateway outage | `GatewayError` → HTTP 502 and retry UI; unreachable on verify → `pending` | `payments.py:124-148, 186-187`, `checkoutPage.js:493-505` |
| Persistence | `orders.payment_method/status/reference` | `models.py:166-173` |
| Admin gate | an order paid by Safepay cannot be set `confirmed` until `payment_status == "paid"` | `admin.py:113-117, 207-215` |
| Paid email | `send_payment_update` (only if SMTP configured) | `mailer.py:208-231` |
| Sandbox vs production | env-driven: `SAFEPAY_ENVIRONMENT`, `SAFEPAY_API_BASE`, `SAFEPAY_CHECKOUT_BASE` default sandbox URLs; production requires changing all three consistently (no automatic coupling/validation) | `config.py:117-119` |
| Secrets | secret key never sent to browser; `payment-info` returns only a boolean | `orders.py:128-132` |

### 18.2 Tests
`test_safepay.py` — **26 tests, all passed [X]**: signature algorithms vs SDK, tracker validation, start/reuse, forged/unsigned return, amount mismatch, failed/cancelled, unreachable gateway, missing keys, COD/closed orders, webhook signature, reconcile, "real sandbox record shape", only COD/Safepay accepted. They use a **fake gateway and fake DB** — live Safepay sandbox traffic was **not** exercised in this audit **[NV]** (the thesis states Safepay configured in sandbox, no payment made [H]).

### 18.3 COD
`payment_status="cod"`, no gateway call; order `pending` → admin confirm/ship/deliver/cancel; confirmation email if SMTP configured. Verified statically; no COD end-to-end test.

### 18.4 Outdated references (not modified)
- **EasyPaisa** — SRS (11 hits: OE-6, DC-6, DC-8, UC-13, FR-11, PER-9…), SDD (12), Thesis v1.1/Project Report (17: requirement tables, Table 3.30 "selects COD or EasyPaisa… planned", sequence diagram text, RTM), original sequence/activity diagrams, `PAY_LABEL.easypaisa` in JS, `mailer.py:57`.
- **JazzCash** — HEAD commit `9dfb93c` (service + tests), now deleted from the working tree; labels remain in `admin.py:116-117,212`, `mailer.py:56`, `adminPage.js:33,248`, `checkoutPage.js:70`, `track-order.html:95`, `test_safepay.py:365`.
- **NayaPay** — `orders.py` (validator, reuse check, payment-info field), `admin.py` (`PAYMENT_TRANSITIONS`, `PATCH /orders/{id}/payment` — the only way a legacy order is settled), `mailer.py`, `config.py:104-105`, `models.py:166-173`, `diagram-review-report.md` (claims NayaPay is an "implemented payment choice" — **incorrect**: new orders reject it).

### 18.5 Payment risks
Unpaid Safepay orders **hold stock indefinitely** (no expiry/auto-cancel); price in Safepay is rounded to 2 decimals (consistent); webhook disabled unless public HTTPS; reconcile-on-GET design; two-step order/payment means abandoned `awaiting` orders accumulate; no refund/chargeback handling (Safepay states `REFUND`/`REVERS` are treated as "not paid" only).

---

## 19. Testing and Test Coverage Analysis

### 19.1 Executed in this audit [X]
| Suite | Command | Result |
|---|---|---|
| Backend pytest | `backend/venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` (bytecode writing disabled) | **341 passed, 1 warning** in 27.4 s |
| Frontend Node | `node --test tests/*.test.mjs` | **61 passed, 0 failed** |
| Side-effect check | file count in `backend/storage` and `git status` hash before/after | **identical** — no project files changed |

### 19.2 Historical [H]
`docs/project report/testing-evidence/unit-testing/backend-pytest.txt` (12 Dec: 341 passed), `frontend-node.txt` (61 passed), `FINAL_STABILIZATION_PROGRESS.md` (17 Oct: 341/61 plus Playwright suites for demo flow, scan progress, 3D toolbar, store smoke, About slider). The browser suites live in a scratchpad **outside the repo** and cannot be re-run. `system-testing/api-upload.txt` (12 Dec): `POST /api/upload` with `room-before.jpg` **exceeded the 300 s curl limit, no HTTP response** — this contradicts thesis Table 6.3 (1.8–4.4 s, 17 Oct). Either the later environment/model state changed or the earlier measurement is not reproducible: **unresolved**.

### 19.3 Test inventory (16 modules)
| Module | Tests | Covers |
|---|---|---|
| test_camera_pose | 47 | pose maths |
| test_zone_fit | 29 | per-zone fit + routes |
| test_safepay | 26 | payment (fake gateway) |
| test_room_3d | 28 | 3D service + route |
| test_30_percent | 25 | **ImageValidator (9)**, obsolete static catalog (8), unused MarkerDetector (2), RoomAnalyser (6) |
| test_free_space | 24 | free-space |
| test_grouped_layout | 20 | layout routes |
| test_layout_service | 17 | layout |
| test_abo_pipeline | 12 | asset pipeline |
| test_scan_progress | 11 | progress |
| test_room_size_filter | 11 | `fits_room`, upload param validation |
| test_room_view_geometry | 11 | geometry |
| test_zones | 9 | zones |
| test_production_hardening | 6 | admin throttle, log masking, DB URL |
| test_room_analyser_glazing | 6 | glazing |
| test_occlusion_refresh | 5 | occlusion |
Frontend tests (5 files): layoutGeometry, photoProjection, roomSize, roomViewMath, scanStages — all geometry/progress maths; **no test of cart, checkout, search, filters, reviews, tracking.**

### 19.4 Coverage by use case
| UC | Automated tests | Coverage |
|---|---|---|
| UC-01 | none | ❌ |
| UC-02/03 | none (backend `q`, colour filter, frontend filters) | ❌ |
| UC-04 | ImageValidator, progress, room-size params | ✅ partial (no real-image E2E) |
| UC-05 | zone fit, free space, pose, 3D; **no** CLIP ranking/ filters / feedback learning | ⚠️ |
| UC-06/07 | none | ❌ |
| UC-08/12 | n/a | — |
| UC-09 | none (only reconcile tested) | ❌ |
| UC-10/11 | only "accepted payment methods" | ❌ (stock locking, totals, validation untested) |
| UC-13 | 26 Safepay tests | ✅ (fake gateway) |
| UC-14 | none | ❌ |
| UC-15 | none | ❌ |
| Admin | only login throttle | ❌ order transitions, stock restore, product CRUD untested |
| Mailer | only log-masking | ❌ |

### 19.5 Outdated tests
`test_30_percent.py::TestCatalog` (static catalogue no longer used by the app), `::TestMarkerDetector` (module unused). `CLAUDE.md` known-failure note obsolete.

### 19.6 Not verifiable without external services
Gemini/Groq/HF analysis, real Safepay sandbox payment and webhook, SMTP email, PostgreSQL contents/performance, real-device responsiveness, load (PER-10), upload latency (PER-1…7).

---

## 20. Documentation Inconsistencies

### 20.1 Document vs code
| # | Document | Says | Code reality | Severity |
|---|---|---|---|---|
| 1 | SRS DC-3, OE-4, SDD §5 | MongoDB Atlas | PostgreSQL | **Critical** |
| 2 | SRS OE-6, DC-6/8, UC-13, FR-11, PER-9; SDD; Thesis | EasyPaisa | Safepay + COD | **Critical** |
| 3 | SRS UC-08/12, FR-07 | Favorites, Discount | absent | **Critical** (requirements vs product) |
| 4 | SRS intro/FR-03 | Gemini is the room-analysis engine | optional, unconfigured, not used for ranking | High |
| 5 | SRS FR-02, PER-5 | JPG/PNG ≤5 MB | JPEG/PNG/WEBP ≤10 MB, min 200 px per thesis (`image_validator` has no 200 px rule — thesis Table 3.30/4.1 says "rejects <200×200"; code checks only `w<1 or h<1`) | High |
| 6 | Thesis Table 4.1 | validator "rejects images smaller than 200 by 200 pixels" | **not in code** (`image_validator.py:62-66`); the test `test_accepts_small_but_readable_image` confirms | High |
| 7 | Thesis Table 3.31 | FR-04 Planned, FR-05 partial, FR-11 "gateway planned", UC-15 Planned | search done, material/style filters done, Safepay done, reviews done | High |
| 8 | Thesis Table 3.30/3.31 | "480 product photographs" | 293 products (`clip_cache.npz`, stabilization log) | Medium |
| 9 | Thesis Table 3.31 FR-06 | "quantity is selected on the product page" | stepper not connected | High |
| 10 | Thesis §4 "Data Representation" | User/Payment/Feedback/Discount planned; "Feedback class planned" | `Review` + `Feedback` tables exist; Order carries payment | Medium |
| 11 | Thesis Table 4.2 REST list | 7 endpoints | 60+ endpoints exist | Medium |
| 12 | Thesis Ch. 6 / Table 6.3 vs `api-upload.txt` | 2–4 s scans vs 300 s timeout | contradictory evidence | Medium |
| 13 | SRS caption mismatches | e.g., "Table 3-2 … Upload Room Image" caption above UC-02 content; "Table 3-3 … Get AI Recommendations" above UC-03 | | Low |
| 14 | SRS vs Thesis | SRS version "1.0", "Bachelor … (20xx-20xx)", supervisor `<Supervisor's Name>` placeholder | | Low |
| 15 | SDD Fig numbers | text refers to Fig 3-1, 3-10, 3-11, 7.3, 7.4 inconsistently | | Low |
| 16 | SDD RTM (Table 7.1) | FR-01…FR-15 differ from SRS FR-01…FR-12 (e.g., FR-02 = Search in SDD, Upload in SRS) | **High** (traceability broken) |
| 17 | SDD §4.1 "Class Diagram" text | describes *Use Case Diagram* | copy/paste error | Low |
| 18 | `diagram-review-report.md` | "NayaPay and COD are also implemented payment choices" | NayaPay rejected for new orders | Medium |
| 19 | `CLAUDE.md` | "1 known stale failure"; `docs/dev-notes/README.md` | 0 failures; docs missing | Low |
| 20 | Thesis title/SRS | "Augmented Reality" | no live AR | Note (approved to keep official title) |
| 21 | Prior `USE_CASE_IMPLEMENTATION_AUDIT.md` | UC-01 implemented, UC-15 implemented w/o purchase rule, UC-06 implemented | this audit downgrades UC-01 and UC-06 to partial | — |

### 20.2 Internal (document vs document)
SRS vs SDD RTM IDs (item 16); SRS UC-14 actor "System" vs diagram actor "Actor1"; thesis Ch. 4 describes EasyPaisa while thesis Ch. 5/6 describe Safepay; thesis Fig 4.x still use pre-Safepay diagrams while Fig 5.1 shows the implemented architecture.

### 20.3 Diagram copies (hash comparison) [S]
`docs/project report/diagrams/*.png` contains the **original** (stale) diagrams; `docs/project report/new diagrams/*.png` the corrected set; `diagrams/thesis diagram img/*.png` a **third set** of different hashes — its `use-case-diagram.png` is the **stale** use-case diagram (shrunk) while its `erd-diagram.png`, `system-architecture.png`, `state-order-lifecycle.png` etc. were not individually opened. **Three competing diagram sets exist; which one the thesis embeds cannot be confirmed from `.docx` text alone** (thesis v1.1 text still describes User/Cart/Payment classes and the EasyPaisa sequence, i.e., the stale set).

---

## 21. Missing Functionality

| Item | SRS ref | Impact |
|---|---|---|
| Favorites (add/remove/list, no duplicates) | UC-08, FR-07, USE-6 | Missing feature (if retained in scope) |
| Discount/coupon (validate, recalc total, show) | UC-12 | Missing feature |
| Stored/downloadable receipt generated after verified payment | UC-14, FR-12 | Missing artefact |
| Cart quantity (add multiple, update, totals with qty) | FR-06 | Functional gap |
| Availability on product detail page | UC-01, FR-01 | UI gap |
| Not-found redirect on product page | UC-01 A1 | UI gap |
| Purchase-gated feedback | UC-15 precondition | rule gap |
| "AI service unavailable" error with retry | UC-05 A1 | behaviour gap |
| Gemini-derived room characteristics feeding recommendations | UC-05, FR-03 | design divergence |
| Order History / account-less identity stronger than phone | UC-09 | security |
| Load/performance verification | PER-1…10 | evidence gap |

---

## 22. Partially Implemented Functionality

| UC | What exists | What is missing |
|---|---|---|
| UC-01 | catalogue → detail, gallery, specs, 3D view, reviews | stock/availability on page; redirect on 404; real description |
| UC-05 | full local CV + CLIP + fit pipeline, 3D | Gemini/AI role per SRS; AI-unavailable error; (cloud keys empty here) |
| UC-06 | add from card/page, out-of-stock block on cards | quantity; stock block on detail page; server cart |
| UC-14 | confirmation screen + emails | persisted receipt; receipt after payment confirmation; email disabled without SMTP |

---

## 23. Technical Issues and Risks

| # | Risk | Evidence | Severity |
|---|---|---|---|
| 1 | Order lookup by phone leaks email + address | `orders.py:247`, `OrderOut` | **High** |
| 2 | Dead quantity UI misleads users; qty always 1 | `productDetailPage.js:293-314`, `ordersApi.js:27` | High |
| 3 | Safepay implementation exists only in **uncommitted** working tree; HEAD still ships JazzCash; ~60 modified files uncommitted | `git status`, `git log` | **High** (loss risk) |
| 4 | Unpaid Safepay orders hold stock forever | no expiry job | Medium |
| 5 | `GET` endpoints trigger outbound payment calls (up to ~60 s) | `payments.reconcile` | Medium |
| 6 | Row lock held during external HTTP | `payments.py:106` | Medium |
| 7 | Scans are single-file (`_SCAN_LOCK`); PER-10 unverifiable; conflicting latency evidence (300 s timeout) | `upload.py:295`, `api-upload.txt` | **High** (demo risk) |
| 8 | Hard-coded localhost URLs; CORS only :5500 | `config.js:3`, `admin.py:46`, `config.py:25` | Medium (deployment) |
| 9 | In-memory rate limiters reset on restart/multi-worker | `reviews.py:38`, `admin_auth.py:44` | Low |
| 10 | Public, unauthenticated event ingestion and reviews | `events.py`, `reviews.py` | Low–Medium |
| 11 | Webhook only works with a public HTTPS URL | `config.py:113-115` | Low |
| 12 | Cloud AI clients have no request timeouts (noted in log) | `FINAL_STABILIZATION_PROGRESS.md` | Medium |
| 13 | Uploads/processed images never cleaned | same | Low |
| 14 | `DEBUG` default true | `config.py:23` | Low |
| 15 | No migrations; manual `ALTER TABLE` | `seed.py` | Medium |
| 16 | No FK/CHECK constraints; phone not indexed | `models.py` | Low |
| 17 | Classifier endpoint advertised but 503 | `classify.py`, missing weights | Low |
| 18 | Duplicate/dead modules & stale legacy payment code | §4.3 | Low (maintainability) |
| 19 | SMTP unconfigured → no emails, no receipt substitute | `.env` | Medium for UC-14 |
| 20 | Project title "AR" vs photo-based 3D | — | Note |

---

## 24. Recommended Implementation Order

(For approval — nothing started.)

1. **Fix the quantity path** (product page stepper → `cart.add(product, qty)`, quantity in cart drawer/checkout, stock cap, detail-page stock block, availability line on product page). Small, closes UC-06, FR-06, UC-01 gap.
2. **Privacy fix for order tracking** (require order id + phone, or return a redacted view without email/address).
3. **Receipt (UC-14/FR-12):** generate and store a receipt after payment is verified (COD at order placement); show it on `payment-result`/confirmation and via a download/print endpoint; keep email as an extra.
4. **Decide Favorites (UC-08) and Discount (UC-12):** either implement (favourites in `localStorage` + optional table; coupon table + `POST /api/coupons/validate` + server-side total) **or formally remove them** from SRS/thesis/diagrams. Recommendation: implement favourites (small, guest-friendly) and a simple coupon; otherwise descope in writing.
5. **UC-15 rule:** decide whether to enforce "purchased product" (e.g., order id + phone) or amend the SRS.
6. **UC-05 alignment:** add the "AI unavailable" message path and either feed cloud scene data into recommendations or revise SRS wording to the CLIP-based design.
7. **Clean legacy payment code** (NayaPay/JazzCash/EasyPaisa branches, admin payment endpoint, labels) and add expiry for unpaid Safepay orders.
8. **Tests:** order placement/stock locking, search/filter, cart, reviews/feedback, tracking, admin transitions, receipt, recommendation ranking; retire obsolete `TestCatalog`/`TestMarkerDetector`.
9. **Performance evidence:** reproduce the 300 s upload timeout vs 2–4 s claim; measure PER-1…7; decide on PER-10 scope.
10. **Documentation synchronisation (last, after code is final):** SRS, SDD, thesis Ch. 3/4, status tables 3.30/3.31, all diagrams (use case with correct UML, class, sequence incl. Safepay order-first flow, activity, ERD, DFDs, package), RTM IDs; commit the working tree.

---

## 25. Final Project Completion Assessment

| Dimension | Assessment |
|---|---|
| Core e-commerce (browse → buy → track) | **~85 %** — complete except quantity, receipt, discount, favourites |
| Room scanner / recommendations / 3D | **~90 %** of what is built; deviates from the SRS design but is delivered and well tested at the geometry level |
| Payments | Safepay + COD **complete in code**; live validation pending |
| Documentation accuracy | **Low** — core SRS/SDD and most original diagrams are inconsistent with the system |
| Test evidence | Strong for geometry/payment/progress, **absent for commerce core** |
| SRS use cases: 9 / 15 implemented, 4 partial, 2 not implemented | ≈ **73 %** counting partials as half (9 + 2 = 11 of 15) |

---

# Final Summary

| Metric | Value |
|---|---|
| Total use cases (SRS) | **15** |
| Implemented | **9** |
| Partially implemented | **4** |
| Not implemented | **2** |
| Not verifiable | **0** (sub-aspects flagged [NV]) |
| Requirements verified | **49** — 12 FR + 20 NFR (USE-1…10, PER-1…10) + 10 design constraints (DC-1…10) + 7 operating-environment items (OE-1…7). FR: 7 / 4 / 1 (impl / partial / not). NFR: 7 met statically, 1 not met (USE-6), 1 at risk (PER-10), 11 not verifiable |
| Classes checked | **74** backend classes enumerated and confirmed present + 6 ORM models verified column-by-column + 11 SDD classes compared + ~65 Pydantic schemas listed + 1 JS class. CV/3D class internals not audited line by line |
| Diagrams checked | **11** original SRS/SDD diagrams; **11** corrected `new diagrams`; **5** `_final` diagrams (4 opened/verified, 1 by build notes) plus hash-comparison of 33 further PNG copies; 6 guide `.mmd` listed but not verified |
| Test runs this audit | Backend **341 passed**, frontend **61 passed** |

**Critical inconsistencies:** (1) MongoDB vs PostgreSQL; (2) EasyPaisa vs Safepay/COD (plus JazzCash/NayaPay leftovers); (3) Favorites and Discount specified but absent; (4) registered users/cart/payment tables vs guest checkout; (5) SDD traceability IDs don't match SRS; (6) thesis claims quantity selection and 200 px minimum that the code lacks; (7) three competing diagram sets, with the stale set apparently still the one in the thesis text; (8) conflicting scan-time evidence (2–4 s vs 300 s timeout).

**Highest-priority missing functionality:** cart quantity, order-tracking privacy fix, receipt generation, then Favorites and Discount (implement or formally descope).

---

# ADDENDUM — Clarification and Verification Pass (2026-12-14)

Read-only. Re-checked directly against the code and `git`; nothing in the project was changed. This addendum **supersedes** the main text wherever they differ (see "Corrections" below).

## A. Corrected final use-case table

Two separate questions are now kept apart: **Status** (does the code deliver the use case's flow?) and **Verification level** (how was it checked?).

| UC | Name | **Status** | Verification level |
|---|---|---|---|
| UC-01 | View Product Details | **PARTIALLY IMPLEMENTED** | static; no tests |
| UC-02 | Search Product | **IMPLEMENTED** | static; no tests |
| UC-03 | Filter Products | **IMPLEMENTED** | static; no tests |
| UC-04 | Upload Room Image | **IMPLEMENTED** | static + 31 related tests passed; real upload not run |
| UC-05 | Get AI Recommendations | **PARTIALLY IMPLEMENTED** | static + geometry tests passed; ranking untested; timing unverified |
| UC-06 | Add to Cart | **PARTIALLY IMPLEMENTED** | static; no tests |
| UC-07 | Remove from Cart | **IMPLEMENTED** | static; no tests |
| UC-08 | Manage Favorites | **NOT IMPLEMENTED** | grep-confirmed absent |
| UC-09 | Track Order | **IMPLEMENTED** (with a security defect, §C) | static; no tests |
| UC-10 | Checkout | **IMPLEMENTED** | static; no tests |
| UC-11 | Place Order | **IMPLEMENTED** | static; one COD test in `test_safepay.py` |
| UC-12 | Apply Discount | **NOT IMPLEMENTED** | grep-confirmed absent |
| UC-13 | Make Payment | **IMPLEMENTED — sandbox-configured, live transaction unverified** | static + 26 tests against a fake gateway |
| UC-14 | Generate Receipt | **PARTIALLY IMPLEMENTED** | static |
| UC-15 | Provide Feedback | **IMPLEMENTED** (purchase precondition not enforced) | static; no tests |

**Corrected counts: 15 total — 9 implemented, 4 partially implemented, 2 not implemented, 0 not verifiable. Unchanged from the main report.** No use case changed status in this pass.

### Why UC-13 is not in the "partial" group
- **Status measures the use case's flow, not proof from a live gateway.** The Safepay flow is fully coded: order → tracker creation → redirect → signed return → server-side tracker verification (merchant key, amount, currency, state) → `paid`, plus failure, cancel, retry and reconcile paths. Nothing in the SRS flow for UC-13 (select method, pay, status updates only after gateway confirmation, retry on failure) is missing. COD is a complete second path.
- **What is *not* proven:** no real call to Safepay was made in this audit. The 26 tests use a fake gateway and a fake DB, so they prove our logic, not Safepay's actual responses. I therefore marked the verification level as "live transaction unverified" instead of lowering the status. If you prefer a stricter rule ("no live evidence → partial"), UC-13 would become partial and the counts 8 / 5 / 2. I kept the first rule because UC-02, 03, 07 and others are likewise only statically verified.
- **Sandbox vs production:** `.env` has Safepay keys set with `SAFEPAY_ENVIRONMENT=sandbox` (values not displayed). `config.py` defaults the API and checkout base URLs to the sandbox hosts. Production processing is **not** configured or tested: it needs production keys, `SAFEPAY_ENVIRONMENT`, and both base URLs changed together (no code checks they agree), a public HTTPS site for the return/cancel/webhook URLs (`_PUBLIC_BASE` is hard-coded to localhost), and `SAFEPAY_WEBHOOK_SECRET` for the webhook. The thesis states sandbox-only [H]. This is a deployment gap, not a missing use-case flow.

### Re-verification evidence for the five pay-attention use cases
| UC | Re-checked evidence | Result |
|---|---|---|
| UC-01 | `productDetailPage.js`: grep for stock/availability finds **no match**; line 51 prints "Product not found." with no redirect | Partial confirmed |
| UC-05 | `recommendation_service.py:283 recommend(...)` parameters contain no scene/Gemini input (room image, filters, room size, style, zone, report, upload id); cloud keys empty | Partial confirmed |
| UC-06 | `cart.js` has no quantity field; `ordersApi.js:27` sends `i.quantity \|\| 1` and cart items carry none, so it is always 1; stepper (`productDetailPage.js:293`) never reaches `cart.add`; stock is checked on cards (`productCard.js:149`) but not on the detail page. **The backend already supports quantity** (test at `test_safepay.py:370` orders `quantity: 2`) | Partial confirmed — gap is frontend-only |
| UC-13 | see above | Implemented, live unverified |
| UC-14 | grep for receipt/invoice/PDF in code: only NayaPay-related text and the email bodies; no receipt model, route or page | Partial confirmed |

## B. Corrections to the main report
1. **Git counts:** the main text said "~60 modified files". Actual `git status` (excluding tracked `.pyc` files): **218 modified, 2 deleted, 161 untracked**. 20 `__pycache__` files are tracked by git.
2. **`test_safepay.py:365`:** I had listed it as a stale legacy reference. It is a **negative test** that `jazzcash` and `nayapay` orders are rejected with HTTP 422 — correct behaviour, not outdated code.
3. **Order tracking page does not display email or address** (only order number, status, payment text, items and total). The exposure is in the **API response**, not the page (§C). The main report's wording suggested the page shows it.
4. All other findings stand, including thesis Table 4.1's "200×200 minimum" being absent from the code (`image_validator.py:63` only rejects images under 1×1).

## C. Security — order tracking exposure (verified)

| Question | Finding |
|---|---|
| Endpoint | `GET /api/orders/by-phone/{phone}` |
| File / function | `backend/app/api/orders.py:247` `get_orders_by_phone` |
| Authorization | **None.** No token, order number, e-mail or OTP; only a length check (≥10 digits after stripping non-digits) |
| Rate limiting | **None** in `orders.py` (grep) |
| Returned fields (`OrderOut`, `orders.py:108`) | `id`, `customer_name`, **`customer_email`**, `customer_phone`, **`shipping_address`**, `payment_method`, `payment_status`, **`payment_reference`** (Safepay tracker token), `items`, `total_amount`, `status`, `email_sent` |
| Does the frontend show it? | `track-order.html:90-104` renders only id, status, payment text, items, total, and a "Pay now" link. **The page does not show name, email or address.** |
| Can someone with another customer's phone number get their data? | **Yes.** Anyone can call the endpoint directly (browser, `curl`) and receive the name, e-mail, address, phone and order contents for every order on that number. Pakistani mobile numbers are 11 digits with a common prefix, so guessing or enumerating them is feasible because there is no throttle. Extra side effect: each call may trigger outbound Safepay lookups for unpaid orders (`reconcile_safepay`). |
| Also affected | `POST /api/orders` returns the same `OrderOut` to the buyer (fine, it is their own data). `POST /api/payment/safepay/{id}/start` accepts any sequential order id without proof of ownership (low impact: it only creates or reuses a payment link for an unpaid Safepay order). |

**Severity: High** (personal data disclosure — name, address, e-mail, phone — to an unauthenticated caller; low attack effort; large effect on privacy. It does not allow changing orders or taking payments.) The existing progress log already lists it as an "accepted risk", but it is not mentioned in the SRS.

**Recommended fix (not implemented):** a dedicated response model for the public lookup that omits `customer_email`, `shipping_address`, `payment_reference` and the full phone; require **order number + phone** (both) to look up an order, which fits the guest model and needs no login; add a per-IP rate limit like the review and admin limiters; keep the full `OrderOut` only for the order creator's immediate response and the admin API. No database change is needed.

**Priority:** it is a small, self-contained change and should be done **first or alongside the cart-quantity fix**, before showing the system to others with real data. It is the only item whose delay increases harm; the rest are feature gaps.

## D. Safepay and Git status (verified)

| Item | Finding |
|---|---|
| Branch | `feature/3d-room-layout` |
| HEAD | `9dfb93c` "Add JazzCash payment gateway; remove docs folder" |
| HEAD content | `payments.py` at HEAD has **0 Safepay and 52 JazzCash** references; `services/jazzcash.py` and `tests/test_jazzcash.py` exist at HEAD. **No Safepay file exists in any commit.** |
| Working tree | `payments.py` modified (296 insertions / 146 deletions across `payments.py` and `orders.py`); `services/safepay.py` and `tests/test_safepay.py` are **untracked (new)**; `jazzcash.py` and `test_jazzcash.py` **deleted**; `docs/` is untracked. In total 218 modified, 2 deleted and 161 untracked entries. |
| Safepay files | `backend/app/services/safepay.py`, `backend/app/api/payments.py`, `backend/tests/test_safepay.py`, plus `orders.py`, `config.py`, `admin.py`, `mailer.py`, `db/models.py`, `main.py`; frontend `ordersApi.js`, `checkoutPage.js`, `config.js`, `payment-result.html`, `track-order.html`, `about.html` |
| Is Safepay fully implemented in the working tree? | **Yes, in code**: start, return with signature check, server-side verification, cancel, webhook (off unless secret set), status, reconcile, retry UI, admin payment gate. **Not proven against the live sandbox**, and **production is not configured** (§A). |
| Do tests match Safepay or legacy? | `test_safepay.py` (26 tests) tests **Safepay**; the only legacy mention is the negative test above. `test_jazzcash.py` is deleted from the working tree (still in HEAD). All 341 tests passed in this audit against the working tree. |
| Legacy references still in code | NayaPay/JazzCash/EasyPaisa: 53 occurrences in 9 files (`admin.py` 11, `orders.py` 18, `config.py` 3, `models.py` 2, `mailer.py` 9, `test_safepay.py` 1, `adminPage.js` 5, `checkoutPage.js` 3, `track-order.html` 1). Not removed, per instruction. |
| Difference committed vs working tree | A checkout of HEAD would give a **JazzCash** store with no Safepay, no 3D room/layout services, no room-size tests; the working tree gives Safepay + COD. **If the working tree is lost, the Safepay work is unrecoverable** — nothing was reverted, staged or committed in this audit. |

## E. Missing use cases (verified)

Grep over all `*.py`, `*.js`, `*.mjs`, `*.html`, `*.css` in `fyp-for-me` for favourite/favorite/wishlist/coupon/promo code/discount returned **no matches** (the earlier "promo" hits were unrelated scanner CSS and are not in this regex). No model in `db/models.py` (six tables), no router among the 12, no frontend page, no test. **Both are genuinely absent.**

Requirements that would have to be implemented, taken from SRS 1.2 only (no login assumed — RoomFit is guest-only and the SRS names no account requirement for these two):

**UC-08 Manage Favorites (FR-07, USE-6):** add a product to favourites; remove it; prevent duplicates; list favourites; add/remove in one interaction. *Open decision (SRS is silent):* where the list lives. For a guest store the only SRS-consistent choice is per-browser storage (like the cart) since the SRS has no accounts; a server-side list would need an identity the project does not have.

**UC-12 Apply Discount:** enter a discount code at checkout; validate it; recalculate and show the total; reject invalid codes (SRS A1) *[corrected later: the SRS says only "invalid coupon", it never mentions expiry; see the UC-12 requirements analysis]*; the order total must use the discount. *Open decisions (SRS gives none — I will not invent them):* discount type (percent or fixed), validity rules, usage limits, and who creates codes (admin screen or seed data).

## F. Partially implemented use cases — required work

> Only what the SRS requires is listed. Items marked **(decision)** need your rule.

### UC-01 View Product Details
- *Exists:* detail page, gallery, price, category, dimensions, style/material/colour when recorded, 3D view, reviews, API `GET /api/products/{id}` (returns `stock`).
- *Missing:* availability on the page; redirect to the catalogue when the product is not found.
- *Files:* `frontend/assets/js/pages/productDetailPage.js` (render near line 76-140, not-found at line 51).
- *DB / API:* none (`stock` is already returned).
- *Frontend:* show In stock / Only N left / Out of stock; on not-found, redirect to `products.html` (optionally with a toast).
- *Tests:* a small frontend test of the stock-label function; a backend test that `/api/products/{id}` returns `stock` and 404s for hidden/missing ids.

### UC-05 Get AI Recommendations
- *Exists:* the complete local pipeline and 3D room; recommendations ranked by CLIP + colour/light/space + feedback.
- *Missing against the SRS:* the AI-unavailable error (A1) and the Gemini analysis driving the recommendation (FR-03).
- *Files:* `services/image_processor.py` (cloud step around lines 244-248), `services/scene_pipeline.py`, `services/recommendation_service.py:283`, `api/upload.py`, `scannerPage.js`.
- *DB:* none. *API:* the upload response could carry a flag/notice stating whether cloud analysis ran. *Frontend:* show that notice.
- *(decision)* Either (a) change the SRS to describe the CLIP-based design that exists (no code risk), or (b) feed cloud scene data into `recommend()`. Cloud keys are empty, so (b) cannot be tested here. I will not choose for you.
- *Tests:* recommender unit tests (hard filters, ranking, stock exclusion) — currently none; a test for the failure notice.

### UC-06 Add to Cart
- *Exists:* add and remove from cards and the product page; localStorage persistence; the **backend already accepts `quantity`** and prices it server-side.
- *Missing:* quantity on cart items; quantity update in the cart drawer and checkout; stock block on the detail page; totals using quantity.
- *Files:* `components/cart.js`, `components/navbar.js` (drawer), `pages/productDetailPage.js` (`initQuantity`, `addToCart`), `pages/checkoutPage.js` (order summary total), `api/ordersApi.js:27`.
- *DB / API:* none. *Frontend:* store `quantity`, cap at stock, migrate old `srm_cart` entries (no quantity) to 1.
- *Tests:* frontend tests for cart add/update/remove/total; a backend test for ordering `quantity > 1`, over-stock rejection (409) and total.

### UC-14 Generate Receipt
- *Exists:* confirmation screen after ordering; confirmation and payment emails (SMTP currently unconfigured).
- *Missing:* a receipt produced after payment verification (FR-12) that is stored/associated with the order and viewable.
- *Files:* `api/orders.py`, `api/payments.py` (`_confirm`), `services/mailer.py`, `frontend/pages/payment-result.html`, `checkoutPage.js` (`showPlaced`), `track-order.html`.
- *DB:* the SRS requires receipts to be "stored"; the least invasive option is to derive the receipt from the existing `orders` row (no new table); a stored snapshot would need a table or columns **(decision)**.
- *API:* a read endpoint returning the receipt (see §C: it must not be open to a bare phone number). *Frontend:* a printable receipt view.
- *Tests:* receipt only after `paid` (or at COD placement), contents match the order, access control.

## G. Documentation discrepancies
Unchanged from §20 of the main report; headline items: MongoDB vs PostgreSQL; EasyPaisa vs Safepay/COD; Favourites/Discount specified but absent; user/cart/payment classes and tables that do not exist; SDD requirement IDs not matching the SRS; thesis claims "480 products" (catalogue has 293), "quantity selected on the product page" and a 200×200 pixel minimum (code: none); all 11 original diagrams stale; three competing diagram sets; scan-time evidence conflicting (2–4 s vs 300 s timeout).

## H. Recommended implementation order (updated)
1. **Order-tracking privacy fix** (§C) — High severity, small, no DB change.
2. **Cart quantity + detail-page stock/availability + not-found redirect** (UC-06, UC-01) — frontend-only, backend ready.
3. **Receipt** (UC-14) — builds on the order data; needs your storage decision.
4. **Favorites (UC-08)** — smaller of the two missing use cases; no backend needed if per-browser.
5. **Discount (UC-12)** — only after you set the rules (§E).
6. **UC-05 alignment** — after you pick (a) or (b); UC-15 purchase rule decision in the same step.
7. **Commit the working tree** to a branch (with your approval) — protects the Safepay work; remove legacy payment code afterwards.
8. **Tests** for each item above, plus orders/search/reviews gaps.
9. **Production-readiness of Safepay** (live sandbox transaction, production keys/URLs, webhook) and the scan-speed question.
10. **Documentation and diagrams last.**

---

# PHASE 2 — PRIORITY 1: ORDER-TRACKING PRIVACY FIX (2026-12-14)

**Status: implemented, tested, NOT committed.** Only this fix was done. The Safepay and legacy-payment code, the cart, receipts, AI, the thesis and the diagrams were not touched.

## Before changing anything
- Branch `feature/3d-room-layout`, HEAD `9dfb93c`. The working tree already held 218 modified, 2 deleted and 161 untracked entries (including the uncommitted Safepay files). Nothing was reset, cleaned, reverted, staged or committed; the changes were made in place with targeted edits.

## Vulnerability addressed
`GET /api/orders/by-phone/{phone}` (`orders.py`, `get_orders_by_phone`) returned every order on a phone number as `OrderOut`, including `customer_email`, `shipping_address`, `customer_phone`, `customer_name` and `payment_reference` (the Safepay tracker token), with no authentication and no rate limit.

## Fix
The endpoint was **replaced** (not kept alongside) by `GET /api/orders/track?order_id=<n>&phone=<digits>` (`orders.py: track_order`).

| Requirement | How it is met |
|---|---|
| No email / address / tracker token | New response model `TrackedOrderOut`: only `id`, `status`, `payment_method`, `payment_status`, `items` (name, price, quantity), `total_amount`, `created_at`. No name, phone, email, address, `payment_reference`, `product_id` or image. |
| Order number **and** phone | Both query parameters are required (HTTP 422 if either is missing). The old phone-only path no longer exists (now 404). |
| Per-IP rate limit | 10 **failed** lookups per client IP per 15 minutes, then HTTP 429 (`TRACK_MAX_FAILURES`, `TRACK_WINDOW_S`). Same design as the admin-login limiter: successful lookups never count, so real customers are not locked out; once blocked, even correct details wait. In memory (resets on restart). |
| Validate and normalise | `order_id` must be a whole number 1…2,147,483,647 (422 otherwise); phone max 40 chars, stripped to digits, at least 10 (400 otherwise), same normalisation as when orders are placed. |
| Safe errors | A missing order and a wrong phone return the **identical** 404 `"No order matches that order number and phone number."` Phone comparison uses `hmac.compare_digest`. Failed replies never echo any customer data. |
| Legitimate tracking preserved | The track page now asks for order number + phone and shows the same card (status, payment, items, total, "Pay now" for unpaid Safepay). After checkout, "Track this order" links to `track-order.html?order=<id>&phone=<phone>` and looks up automatically. The existing `reconcile_safepay` call is kept, now for the one matched order only. |
| No login / no payment changes | No accounts added; Safepay/COD logic untouched. |

## Files modified
| File | Change |
|---|---|
| `backend/app/api/orders.py` | replaced `get_orders_by_phone` with `track_order`, added `TrackedOrderOut`/`TrackedItemOut`, rate limiter, imports (`hmac`, `time`, `datetime`, `Query`, `Request`), docstring |
| `backend/tests/test_order_tracking.py` | **new**, 28 tests |
| `frontend/config.js` | route `ordersByPhone` → `ordersTrack(orderId, phone)` |
| `frontend/assets/js/api/ordersApi.js` | `fetchOrdersByPhone` → `trackOrder(orderId, phone)` |
| `frontend/pages/track-order.html` | added order-number field, new call, single-order display, preset from `?order=&phone=` |
| `frontend/assets/js/pages/checkoutPage.js` | one line: the "Track this order" link now includes the order number |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_order_tracking.py` | **28 passed** |
| Full backend suite | **369 passed** (341 before + 28 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test tests/*.test.mjs` | **61 passed, 0 failed** |
| `node --check` on `track-order.html`'s script, `ordersApi.js`, `config.js`, `checkoutPage.js` | no syntax errors |
| Search for leftover `by-phone` / `fetchOrdersByPhone` / `ordersByPhone` | none remain |

Coverage of the 28 tests: valid order+phone; phone formats normalised (4 variants); wrong phone; wrong order; missing order vs wrong phone give identical replies; each parameter missing (3); malformed order numbers (5); short or non-numeric phones (3); another customer's order unreachable with my phone or a guessed phone; the old phone-only path is gone; response contains only the allowed fields; email, address, phone, name, tracker token and item internals are absent; failed replies leak nothing; rate limit trips after 10 failures and blocks even correct details; successes don't count; the limit is per client and expires; reconcile runs for the one matched order only.

**Not tested:** a live browser run of the new track page and a real HTTP call to a running server with a real database (only a fake DB and syntax checks were used).

## Remaining security limitations
1. **Order numbers are sequential and the phone is the only second factor.** Knowing an order number and the buyer's phone still returns that order's status and items. This is the minimum the "no accounts" design allows; the rate limit makes guessing impractical (10 attempts/15 min/IP) but not impossible for an attacker with many IPs.
2. **The limiter is in memory per process** and keyed on the connection address: it resets on restart, is not shared across workers, and behind a reverse proxy every visitor would share the proxy's address unless forwarded headers are handled.
3. **`POST /api/orders` still returns the full `OrderOut` to the buyer** (their own e-mail, address; `payment_reference` is empty at creation). That is the customer's own data on their own request and was left alone; it is not a lookup path.
4. **`POST /api/payment/safepay/{id}/start` and `GET /api/payment/safepay/{id}/status` accept an order number alone.** Not changed (payment integration was out of scope). They return payment links/status, not personal data.
5. **Admin endpoints** still use one shared password; **events, reviews and recommendation votes** remain public and unauthenticated.
6. The SRS, thesis and diagrams still describe tracking by phone number alone; documents were not updated, per the instructions.

---

# SAFEPAY ENDPOINT SECURITY REVIEW (2026-12-14) — read-only

No code, configuration, credentials, database or git state was changed, and no transaction was made. Evidence is **static code inspection [S]** of `backend/app/api/payments.py`, `backend/app/services/safepay.py`, `backend/app/api/orders.py` (`OrderCreate`, `create_order`), `backend/app/api/admin.py` (`update_status`, `update_payment`, `_payment_gate_open`) and `frontend/pages/payment-result.html`, plus the existing 26 tests in `backend/tests/test_safepay.py`. **Not verified:** how Safepay's live sandbox behaves (tracker states after cancel/expiry, whether a cancelled tracker can be reopened), PostgreSQL row-lock behaviour under real concurrency (the tests use a fake DB where `with_for_update()` does nothing).

## 1. Endpoints inspected
| Endpoint | Function (file) | Authentication |
|---|---|---|
| `POST /api/payment/safepay/{order_id}/start` | `start_safepay` (`payments.py:101`) | **none** |
| `GET /api/payment/safepay/{order_id}/status` | `safepay_status` (`payments.py:314`) | **none** |
| `GET\|POST /api/payment/safepay/return` | `safepay_return` (`payments.py:252`) | HMAC signature of the tracker |
| `GET /api/payment/safepay/cancel` | `safepay_cancel` (`payments.py:279`) | none (changes nothing) |
| `POST /api/payment/safepay/webhook` | `safepay_webhook` (`payments.py:285`) | HMAC-SHA512 signature; **off unless `SAFEPAY_WEBHOOK_SECRET` is set** |
| internal | `_confirm` (167), `reconcile` (222), `_order_for_tracker` (244) | — |
| helpers | `verify_signature`, `verify_webhook`, `tracker_problem`, `payment_problem` (`safepay.py:75-159`) | — |
| related | `POST /api/orders` (`orders.py:151`), admin `PATCH /orders/{id}` and `/payment` | admin token |

## 2. Answers to the nine questions
| # | Question | Answer | Evidence |
|---|---|---|---|
| 1 | Can someone who knows another customer's order number get payment information? | **Yes, limited.** `/status` returns `payment_status`, `total_amount` and the order's status; `/start` returns the same plus a **checkout URL that contains the order's Safepay tracker token**. No name, e-mail, phone or address is returned. | `StatusOut`, `StartOut`; no check of who is asking (`payments.py:101-162, 314-324`) |
| 2 | Can someone start or interfere with another customer's payment? | **Start/pay: yes. Block or change the amount: no.** Anyone can obtain the pay link for any pending, unpaid Safepay order (and pay it, or open and abandon it). The amount comes from the database, an existing live tracker is reused, and a second tracker is not opened while the first may be paid, so a stranger cannot replace or re-price the customer's payment. | `payments.py:106-152`; test `test_start_twice_reuses_the_unpaid_tracker` |
| 3 | Can payment status be manipulated through frontend requests? | **Not in the database.** No request can set `payment_status`. Only `_confirm` writes `paid`/`rejected`. `OrderCreate` forces `payment_reference = None` for every method except the (unreachable) NayaPay, and `payment_status` is not an input. The admin payment endpoint only accepts NayaPay orders. **Display only:** `payment-result.html` renders whatever `?status=` says, so a crafted link shows "Payment confirmed" without any payment. | `payments.py:207`; `orders.py:58-69, 226`; `admin.py:264-265`; `payment-result.html:60-120` |
| 4 | Is the signature verified correctly? | **Yes.** HMAC-SHA256 of the tracker with the secret key, constant-time compare, empty tracker/sig/secret rejected, case-insensitive hex. Webhook: HMAC-SHA512 over the compact JSON of `data`, constant-time. Both match Safepay's SDK per the tests. | `safepay.py:71-88`; tests lines 32-48 |
| 5 | Can callbacks be replayed? | **Yes, but harmlessly.** The return signature depends only on the tracker (no timestamp, no order binding), and the webhook signature has no timestamp. A replay reaches `_confirm`, which returns early if already `paid` and otherwise re-asks Safepay, so it cannot create a payment that Safepay did not record. The paid e-mail is sent only on the first transition. | `payments.py:176-177, 273, 304` |
| 6 | Can an order be marked paid without genuine gateway verification? | **No path found.** `payment_status = "paid"` is assigned in one place (`payments.py:207`), after Safepay's own record of the tracker is fetched and checked: merchant key, currency, amount (±0.005), state `TRACKER_ENDED`, a transaction whose tracker matches and whose signature verifies, and the transaction's own currency and amount. The tracker must equal the order's server-created `payment_reference`. A tracker someone creates themselves with our public key cannot match an order. | `payments.py:167-213`; `safepay.py:129-159`; tests 215-249, 308-325 |
| 7 | Are duplicate payment requests handled safely? | **Mostly.** `start` locks the order row (`with_for_update`) and reuses the unpaid tracker; a paid order returns `paid` with no link; return/webhook for a paid order is a no-op. This relies on PostgreSQL locking, which the tests do not exercise. The reads in `reconcile` from the admin list and order lookup take no lock, so two concurrent confirmations could both send the "payment received" e-mail (duplicate e-mail only). | `payments.py:105-106, 176, 244-249`; `admin.py:186` |
| 8 | Are failed, cancelled and expired payments handled correctly? | **Failed/cancelled/expired: yes, with one important gap.** States containing FAIL, CANCEL, EXPIRE, REFUND, REVERS, VOID, DECLIN, ERROR are never "paid"; failed ones become `rejected` and `start` opens a fresh tracker; `/cancel` changes nothing. **Gap:** a payment that completes **after the admin cancelled the order** is still marked paid (Finding 2). Orders never expire (Finding 4). | `safepay.py:96-98, 125-126`; `payments.py:176-213, 279-282` |
| 9 | Can one customer's payment info expose another's? | **No personal information is exposed**; the responses contain no customer fields. What is exposed is business data (totals, payment/order state of other orders) and tracker tokens inside pay links (Finding 1). | `payments.py:94-98, 307-311` |

## 3. Findings

| ID | Severity | Finding |
|---|---|---|
| **S-1** | **Medium** | **`/start` and `/status` take only a sequential order number.** Anyone can (a) enumerate Safepay orders, their totals and payment/order state; (b) obtain the Safepay checkout link, including the tracker token, for any pending unpaid Safepay order, then pay it, or open and abandon the customer's payment session so the order can be marked `rejected`. Error codes differ (404 missing, 400 not Safepay, 409 closed with the status named), which also reveals which orders exist and how they are paid. No customer personal data. |
| **S-2** | **Medium** | **Money can be taken for a cancelled order.** `_confirm` never checks `order.status`. Admin cancel restores stock (`admin.py:226-239`); `start` refuses non-pending orders, but a checkout page already open at Safepay can still be paid. `/return` or the webhook then sets `payment_status="paid"` on a cancelled order and sends the "payment received" e-mail, with the stock already back on sale. Nothing alerts the admin; refunds are manual. (`reconcile` skips non-pending orders, `/return` and the webhook do not.) |
| **S-3** | **Low–Medium** | **Unauthenticated, unthrottled endpoints that call Safepay and lock rows.** `/status` takes `FOR UPDATE` on the order row and may call Safepay (up to 6 s) via `reconcile`; `/start` holds the lock across `fetch_tracker`/`create_tracker`. A loop over order numbers can lock rows (stalling the admin and the customer's own return/webhook for that order), burn Safepay API quota, and create trackers. No rate limit exists on any payment endpoint. |
| **S-4** | **Low–Medium** | **No expiry for unpaid orders, and unlimited order creation.** `POST /api/orders` is unauthenticated and unthrottled, and an `awaiting` Safepay order holds its stock until an admin cancels it, so a script can lock the whole stock (inventory denial). Abandoned and cancelled payments are never released automatically. |
| **S-5** | Low | `payment-result.html` trusts `?status=` and `?order=` from the URL and does not call the status endpoint (`fetchSafepayStatus` exists but is unused). A crafted link can show a false "payment confirmed" screen. No server state changes. |
| **S-6** | Low | **Webhook:** no timestamp, so signed webhooks can be replayed (harmless, see Q5); the signature is checked over Python's re-serialisation of the parsed `data`, so any payload whose JSON text differs from JavaScript's `JSON.stringify` output (numeric formats, escapes) will be rejected, which fails closed but could silently disable it; the body size is unbounded. Off by default. |
| **S-7** | Low | **Integrity hygiene:** no unique index on `orders.payment_reference` (lookups use `.first()`); a paid order is never re-checked, so refunds/chargebacks after payment are not reflected; tracker tokens are written to the log in clear. |
| **S-8** | Low | **Concurrency is untested.** Duplicate-click and return/webhook races depend on real row locks; the test fake DB ignores them. |
| **S-9** | Info (positive) | No open redirect or reflection: the return redirect base is `FRONTEND_URL`, the `order` value must be digits, and the `message` text is fixed server strings. Safepay URLs are built from server settings, and `fetch_tracker` only ever uses a token equal to the stored `payment_reference`, so there is no path injection. The secret is never sent to the browser or Safepay. |

**No vulnerability found that lets an attacker mark an order paid, change the amount, or read customer personal data through these endpoints.** The reasons are the code facts in Q3, Q4 and Q6.

## 4. Recommended fixes (not implemented)
- **S-1 / S-3:** require proof of ownership for `/start` and `/status`. The least invasive option that fits the guest model is a stateless per-order key, an HMAC of the order number made with a server secret, returned when the order is placed (and by the track lookup after order number + phone), and passed to `start`/`status`. The alternative is order number + phone, as in the tracking fix. Return one generic 404 for every failure, and add a per-IP limit like the tracking one. Make `/status` read without `FOR UPDATE` and release the lock before any call to Safepay.
- **S-2:** in `_confirm`, when the order is not `pending`, do not silently mark it paid: record the payment, log at error level and surface a "paid, needs refund" flag to the admin (decision: a new column or a status value); optionally refuse to cancel a Safepay order whose tracker is still open without checking it first. Admin cancel should check Safepay for a completed payment before restoring stock.
- **S-4:** expire unpaid Safepay orders after a set time (cancel and restore stock after confirming with Safepay that nothing was paid), and rate-limit `POST /api/orders`. The time limit is a business rule that the SRS does not set.
- **S-5:** make the result page ask the status endpoint (with the key) and show only what the server says.
- **S-6 / S-7:** add a timestamp or tolerance to the webhook, cap the body size, add a unique partial index on `payment_reference` for Safepay orders, and mask tracker tokens in logs.
- **S-8:** run the lock tests against a real PostgreSQL test database or a lock-aware fake.

## 5. Tests needed
1. `/start` and `/status` without the key (or with another order's key) return the same generic 404 as a missing order; a correct key works; no tracker token in any error body.
2. Rate limit on `/start`, `/status` and `POST /api/orders` (429 after N, per client).
3. A signed return and a signed webhook for a **cancelled or shipped** order: the payment is recorded and flagged, never silently accepted, and stock is not double counted.
4. Replay: the same signed return and webhook twice give one e-mail and one state change.
5. Return signature for tracker A used against the order that owns tracker B is refused; `order=` in the URL cannot select a different order.
6. Admin cannot mark a Safepay order paid through the NayaPay endpoint (400), and the order cannot be confirmed until `paid`.
7. Expiry job: an unpaid order past the limit is cancelled and its stock restored; a paid one is untouched; a tracker that Safepay says is paid is settled instead of expired.
8. Result page: a forged `?status=success` does not show success when the status endpoint says otherwise (frontend test).
9. Concurrency (real PostgreSQL): two simultaneous `start` calls create one tracker; return plus webhook at the same moment send one e-mail.
10. Webhook: a payload with float/Unicode content signed the way Safepay signs it verifies; an oversized body is rejected.

---

# SAFEPAY FIX: S-1 AND S-3 (2026-12-14)

**Status: implemented and tested with automated tests; NOT committed or staged.** Only S-1 and S-3 were done. S-2, S-4, S-5, S-6, S-7 and S-8 are untouched, as are COD, amounts, currency, merchant settings and credentials.

## What was verified before changing anything
The only callers of `/start` and `/status` were `startSafepay()` in `ordersApi.js` (used by `goToSafepay` in `checkoutPage.js`, both right after placing an order and for the "Pay now" resume link `checkout.html?pay=<id>` from `track-order.html` and `payment-result.html`). `fetchSafepayStatus()` existed but nothing called it. The return and webhook routes do not use these endpoints.

## What changed

### S-1: order number AND phone, in the body
| Before | After |
|---|---|
| `POST /{order_id}/start` (no body) | `POST /{order_id}/start` with JSON `{"phone": "..."}` |
| `GET /{order_id}/status` | `POST /{order_id}/status` with JSON `{"phone": "..."}` (GET now returns 405) |
| Any order number returned totals, state, and the Safepay checkout link (with tracker token) | Needs the order's phone. Wrong phone and nonexistent order return the **same** 404 "No order matches that order number and phone number." No link, token, total or state is in that reply |
| Different errors revealed whether an order exists, is COD or is closed | These details appear only to the verified owner |
| No limit | 10 failed attempts per client IP per 15 minutes, then 429. One budget shared by `/start` and `/status`; successes do not count; once blocked, even correct details wait |
| Phone could not be sent | Phone is read from the body; a phone in the URL is ignored and the missing body gives 422. Short phones give 400. Phone is normalised to digits and compared in constant time, including when the order does not exist |

### S-3: no lock held while Safepay is called
- `start_safepay` now reads the order **without a lock**, calls Safepay, and only then takes the row lock for one short write (`_lock_order`, with `populate_existing`). Under the lock it re-checks: already paid (returns paid), no longer pending (409), or another request attached a tracker meanwhile (uses theirs, so a double click ends with one tracker; the extra unused tracker at Safepay is left abandoned).
- `_confirm` (used by `/status`, reconcile, `/return` and the webhook) now fetches and verifies the tracker **before** locking, then writes the verdict in one place, `_settle`. `_order_for_tracker` no longer locks. `/status` no longer locks at all.
- All verification checks are unchanged: signature, merchant key, currency, amount, `TRACKER_ENDED`, transaction signature. Paid orders still return early, and the "payment received" e-mail is still sent only on the first transition (re-checked under the lock).

## Files modified or created
| File | Change |
|---|---|
| `backend/app/security/order_access.py` | **new** — `authorized_order()`, the shared failure limiter, `NOT_FOUND` |
| `backend/app/api/payments.py` | `OrderAccessIn` body; `start_safepay` and `safepay_status` rewritten; `_lock_order`, `_settle` added; `_confirm` and `_order_for_tracker` stop holding locks across network calls |
| `backend/tests/test_safepay_access.py` | **new**, 39 tests |
| `backend/tests/test_safepay.py` | updated existing tests to send the phone and use POST for status; fake query gained `populate_existing`; limiter reset in the fixture; reconcile test's fake DB gained a query |
| `frontend/assets/js/api/ordersApi.js` | `startSafepay(orderId, phone)`, `fetchSafepayStatus(orderId, phone)` use POST bodies; added tab-only `rememberOrderPhone` / `recallOrderPhone` (sessionStorage, guarded) |
| `frontend/assets/js/pages/checkoutPage.js` | passes the phone after placing an order; "Pay now" resume uses the remembered phone or asks for it (`askPhoneToPay`); a wrong phone shows the prompt again instead of a useless retry; import cache version bumped |
| `frontend/pages/track-order.html` | remembers the phone for the tracked order so "Pay now" does not ask again; import version bumped |
| `frontend/pages/checkout.html` | module cache version bumped (`?v=10`) |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_safepay_access.py` | **39 passed** |
| `tests/test_safepay.py` (existing, adapted) | **32 passed** |
| Full backend suite | **408 passed** (369 before + 39 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test` | **61 passed**, 0 failed |
| `node --check` on `ordersApi.js`, `checkoutPage.js`, the track page script | no syntax errors |

The new tests cover: correct number and phone; wrong phone; nonexistent order; both give the identical reply; missing, empty and URL-only phone; short phone; formats; GET status gone; another customer's link and status unreachable (gateway never called, no token in any error); legitimate start, retry, reuse and rejected-payment retry; legitimate status; COD and closed/paid orders; rate limit across both routes, per client and expiry; **lock tracking** (the fake gateway records any call made while the order lock is held: none for start, reuse, status, signed return or webhook); concurrent double click, paid-meanwhile and cancelled-meanwhile outcomes; signed return, replay (one e-mail), forged return, failed tracker and webhook signature still behave as before.

**Not tested:** real PostgreSQL row locking and concurrency (the fake database only models the lock flag), the real Safepay sandbox, and the changed pages in a real browser (only syntax checks and unit tests).

## Remaining limitations
1. The phone is the only second factor and order numbers are sequential; the limiter (10 failures / 15 min / IP) makes guessing impractical but not impossible from many IPs, and it is in memory (resets on restart, per process, and keyed on the connection address, so behind a proxy all visitors share one budget). It is separate from the tracking endpoint's budget.
2. A stranger who knows both an order number and its phone can still pay or check that order. This is by design for a guest store.
3. A double click can leave one extra, unused tracker at Safepay (harmless, never attached to an order).
4. The result page still trusts `?status=` (S-5), admin-cancelled-then-paid orders are still accepted as paid (S-2), unpaid orders still never expire (S-4), the webhook has no replay window (S-6), no unique index on `payment_reference` (S-7), and real-database concurrency is untested (S-8).
5. If sessionStorage is blocked or the tab was closed, "Pay now" asks for the phone once.

## Migration and deployment requirements
- **No database migration, no new settings, no changed credentials.**
- **Breaking API change:** `POST /api/payment/safepay/{id}/start` now needs a JSON `phone`, and the status check moved from `GET` to `POST /api/payment/safepay/{id}/status` with a JSON `phone`. Frontend and backend must be deployed together; any old cached page calling the old form gets 422/405 until reloaded (cache-version query strings were bumped for this).
- Safepay's return, cancel and webhook URLs are unchanged, so nothing needs changing in the Safepay dashboard.

---

# SAFEPAY FIX: S-2 — PAYMENT AND CANCELLATION OF THE SAME ORDER (2026-12-14)

**Status: implemented and tested with a fake database; NOT committed or staged.** Only S-2 was done. S-4 and the other findings, COD, amounts, currency, credentials, gateway configuration and refunds (none are made) are untouched.

## What was inspected first
- **Cancellation:** `admin.update_status` (`PATCH /api/admin/orders/{id}`): read the order with no lock, checked the transition, restored stock (locking each product), set `cancelled`, e-mailed. It did not look at payments.
- **Confirmation:** `payments._confirm` / `_settle` (return, webhook, status, reconcile): never looked at `order.status`, so a verified payment on a cancelled order became plain `paid` with the "payment received, next in line to be confirmed" e-mail, with the stock already released.
- **Reconcile:** only checked `pending` orders, so a customer who paid on a still-open Safepay page after the cancellation and never came back was never found.
- **Customer screens:** the track page and result page had no wording for such a case (the track page would have printed "undefined").

## Behaviour now

| Situation | Before | After |
|---|---|---|
| Admin cancels an unpaid Safepay order | cancelled, stock released | Safepay is asked first (no lock held). Not paid → cancelled, stock released once, payment stays `awaiting`, one cancellation e-mail |
| Admin cancels, but Safepay already has the payment (customer never returned) | cancelled; payment later accepted as a sale | The payment is verified and recorded, then the cancel proceeds and flags **`refund_required`**; stock released once; one e-mail (the cancellation one, with refund wording; no "payment received") |
| Admin cancels an order already `paid` | cancelled, still shown paid | cancelled and flagged **`refund_required`**; stock released once |
| Safepay cannot be asked during a cancel | cancelled blind | **502, nothing changed** ("not cancelled, please try again"); 503 if Safepay is not configured |
| Payment completes after the cancel (return, webhook, status, reconcile) | marked `paid`, "next in line" e-mail | **`refund_required`**, stock untouched (no re-reserve, no second release), one e-mail saying the order was cancelled and the payment needs refunding (no claim that it was refunded); customer sees a "Payment received for a cancelled order" page |
| Cancel racing a confirmation | last writer wins | Both write under the order's row lock and re-read it: whichever commits first, the other sees it. Cancel then payment → flagged by `_settle`; payment then cancel → flagged by the cancel |
| Replayed return or webhook | one e-mail | still exactly one notification, state stays `refund_required` |
| Forged, unsigned, unfinished, wrong-amount or bad-signature payment | no change | no change (verification untouched); nothing is flagged |
| Rows left as "paid + cancelled" by the old behaviour | stayed that way | flagged `refund_required` the next time their verified payment is seen (return, webhook, or reconcile) |
| COD | — | unchanged (no Safepay check, no flag, same stock and e-mail) |

Verification of signature, merchant key, currency, amount, `TRACKER_ENDED` and transaction signature is unchanged. The admin sees **"Paid — refund required"** (red badge) in the order's payment status. **No refund is made automatically**, and nothing in the system or e-mails says one was made.

## Files modified or created
| File | Change |
|---|---|
| `backend/app/api/payments.py` | `REFUND_REQUIRED`; `lock_order` (renamed from `_lock_order`, shared); `_confirm` gains `tracker`/`notify` options and the new `refund` result; `_settle` handles the cancelled case, legacy rows, duplicates and notifications; new `settle_before_cancel`; `reconcile` also checks cancelled orders still awaiting payment; `/return` message, `/status` ("refund") and `/start` (409 for a refund-required order) updated |
| `backend/app/api/admin.py` | cancelling a Safepay order asks Safepay first (no lock), then locks the order; a paid order cancelled is flagged `refund_required` |
| `backend/app/services/mailer.py` | refund-required wording for the payment e-mail and for the cancellation e-mail |
| `frontend/pages/payment-result.html` | new "Payment received for a cancelled order" message |
| `frontend/pages/track-order.html` | wording for `refund_required` |
| `frontend/assets/js/pages/adminPage.js`, `frontend/pages/admin.html` | label and badge; cache version bumped |
| `backend/tests/test_safepay_cancel.py` | **new**, 26 tests |
| `backend/tests/test_safepay.py` | one fixture row changed from cancelled to shipped (reconcile now deliberately also checks cancelled orders) |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_safepay_cancel.py` | **26 passed** |
| Full backend suite | **434 passed** (408 before + 26 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test` | **61 passed**, 0 failed |
| `node --check` on `adminPage.js` and the scripts of `payment-result.html` and `track-order.html` | no errors |

The new tests cover: cancelling an unpaid order (stock once, no payment mail, Safepay asked, no lock held); no tracker (no Safepay call); cancelling an already-paid order; paying while unrecorded then cancelling; payment landing between the check and the cancel; double cancel; Safepay down or unconfigured (nothing changes); COD unchanged; payment after cancellation via return, webhook (replayed) and reconcile (one notification, stock untouched); cancel landing while a return is verifying; legacy "paid + cancelled" row; `/start` and `/status` on a refund-required order; forged return, unfinished payment, tampered signature, amount and state (nothing recorded); the wording of the three e-mails (no claim of a refund; ordinary e-mails unchanged); the admin row shows the flag.

**Fake database only.** The database used in these tests models rows, stock, a lock flag and staged races (a hook changes the order between two steps of a request). **Real PostgreSQL row locking and true concurrent requests were NOT tested**, so the concurrency guarantees rest on the code's lock-then-re-read pattern (`lock_order` with `populate_existing`), which has not been proven under a real database. Real Safepay sandbox behaviour was not tested either, including what a cancelled tracker does if a customer is still on Safepay's page.

## Deployment considerations
- **No migration, no new settings:** `payment_status` is a 20-character text column and the new value `refund_required` is 15 characters. Nothing else reads the column strictly.
- Deploy backend and frontend together (the admin and result pages know the new value; cache versions were bumped).
- **Existing data:** orders that were already paid after cancellation are only flagged when their payment is seen again. To find them now, an admin can list orders with `status = 'cancelled'` and `payment_status = 'paid'` (not run here).
- Operations: a flagged order must be refunded by hand in the Safepay dashboard. There is no "refunded" state yet, so the flag stays until the order is handled outside the app.

## Remaining limitations
1. **Cancelling cannot close the customer's open Safepay page.** A payment can still arrive afterwards. That is now caught and flagged, never prevented.
2. Cancelled orders still `awaiting` are re-checked with Safepay whenever the admin list loads (capped at 10 per load), so those checks repeat indefinitely. Expiring unpaid orders is S-4 and was not done.
3. After a refund is made by hand there is no way to clear or mark it in the app.
4. The cancel-time check needs Safepay to be reachable; while it is down, orders with a started payment cannot be cancelled (deliberate).
5. If a customer's e-mail is not configured (SMTP is empty here), they see the result only on screen and on the track page.
6. Stock for a cancelled-then-paid order is not re-reserved: the item may already have been sold, which is why a refund is required.

---

# SAFEPAY FIX: S-4 — AUTOMATIC EXPIRY OF UNPAID SAFEPAY ORDERS (2026-12-14)

**Status: implemented and tested with a fake database; NOT committed or staged.** Only S-4 was done. S-5, S-6, S-7, S-8, COD, amounts, credentials, gateway configuration and refunds (none are made) are untouched.

## What was inspected first
- **Order creation** (`orders.create_order`) takes stock under row locks and sets `payment_status` to `awaiting` for Safepay; nothing ever released it unless an admin cancelled. `created_at` (UTC, timezone-aware) is the creation time.
- **Status values:** `pending → confirmed → shipped → delivered`, or `cancelled`; payment values `awaiting, paid, rejected, cod, refund_required (S-2)`. Order status is a free text column (no migration needed).
- **Existing scheduling infrastructure:** none. There is no scheduler, worker or background task anywhere (only the FastAPI lifespan, where models are built). No new dependency was added.
- **Where the old state was read:** admin revenue and trending queries excluded only `cancelled`; the admin and track pages had no label for a new status.

## Rule and states
- A Safepay order that is `pending` and unpaid (`awaiting`, or a `rejected` attempt) **expires when its age reaches 30 minutes** (`ORDER_EXPIRY_MINUTES`, default 30; exactly 30:00 expires, 29:59 does not; `safepay.expiry_due`). It gets **`status = "expired"`**, its stock is released once, and its `payment_status` is left as it was (so a late payment can still be found).
- **Never expired:** COD orders (any age), paid orders, `refund_required` orders, cancelled, confirmed, shipped, delivered and already-expired orders. For these no Safepay call is even made (tests).
- `expired` is final: the admin cannot confirm or cancel it (so no second release), it is excluded from revenue and "trending" (`notin_(cancelled, expired)`), and it shows as "Expired" in the admin filters and badges and on the customer's track page ("expired: not paid within 30 minutes").

## How an order is expired (`payments.expire_order`)
1. Read the order without a lock; if it is not eligible, stop.
2. If it has a Safepay payment, **ask Safepay first** (no lock held) with the existing verification. If Safepay says it was paid, it is **recorded as paid and is a sale, not an expiry**. If Safepay cannot be asked (down, or not configured), the order is **left for the next sweep**, never expired blind.
3. Take the order's row lock, **re-check eligibility under it** (paid, cancelled or expired meanwhile means do nothing), release the stock lines (products locked one at a time, as the admin cancel does) and set `expired`, in one commit. Stock is released only by the one call that makes the `pending → expired` change, so it cannot be released twice by repeated sweeps, several workers, or a cancel racing it.

## Late payments
A payment verified after expiry (return, webhook, status, reconcile) is recorded by the existing `_settle` as **`refund_required`**: the order stays `expired`, **stock is not reserved again**, nobody is told a refund happened, and exactly **one** notification is sent ("payment received for an expired order … needs to be refunded"). Replays of the return or webhook, and repeated reconciles, do not repeat it. The same signature, merchant, amount, currency and transaction checks apply; tampered or unfinished payments change nothing (tests). `reconcile` now looks at `awaiting` orders in any closed state (cancelled or expired), so late payments are found without the customer returning. `start` refuses an expired order (409, no new or retried tracker, no link), and, even before the sweep runs, an order already past its limit is settled on the spot (paid after all, or expired) and then refused.

## Scheduling mechanism and why it does not depend on a timer
| Layer | What it does |
|---|---|
| **Background sweep** (`order_expiry.sweep_forever`, started in the app's lifespan `main.py`) | Sweeps once at startup (so a restart catches up on orders that came due while the server was down) and then every `ORDER_EXPIRY_SWEEP_S` seconds (default 60), in a thread, up to 50 orders per sweep. A failed sweep is logged and the loop continues |
| **Lazy checks** | `payments.reconcile` (called by the admin order list, customer tracking and the status endpoint) and `start` apply the same rule, so correctness does not wait for the timer |
| **Cron fallback** | `python -m scripts.expire_unpaid_orders` runs one sweep (for `ORDER_EXPIRY_SWEEP_S=0`, or as a second safety net) |

**Several workers** may all run the sweep. This is safe because every decision is taken under the order's row lock and re-checked there; a worker that loses finds nothing to do. The only cost is duplicate Safepay look-ups when two workers reach the same order at the same moment. The in-process timer is only a convenience.

## Files modified or created
| File | Change |
|---|---|
| `backend/app/services/order_expiry.py` | **new** — `expire_due_orders`, `sweep_once`, `sweep_forever` |
| `backend/scripts/expire_unpaid_orders.py` | **new** — one sweep from cron |
| `backend/app/services/safepay.py` | pure rule `expiry_due` |
| `backend/app/api/payments.py` | `expire_order`, `order_has_expired`, `CLOSED_STATUSES`/`UNPAID_STATUSES`; `reconcile` rewritten to expire and to check closed orders; `start` refuses expired orders and expires lazily; `_confirm`/`_settle` treat `expired` like `cancelled` |
| `backend/app/config.py` | `ORDER_EXPIRY_MINUTES` (30), `ORDER_EXPIRY_SWEEP_S` (60) |
| `backend/app/main.py` | starts and stops the sweep |
| `backend/app/api/admin.py` | revenue and trending exclude `expired` |
| `backend/app/services/mailer.py` | the late-payment e-mail says "expired" for an expired order |
| `frontend/assets/js/pages/adminPage.js`, `frontend/pages/admin.html`, `frontend/assets/css/admin.css` | "Expired" label, filter and badge; cache version bumped |
| `frontend/assets/css/checkout.css`, `frontend/pages/track-order.html` | expired badge and wording |
| `frontend/pages/payment-result.html` | "closed order" wording for a late payment |
| `frontend/assets/js/pages/checkoutPage.js`, `frontend/pages/checkout.html` | a 409 (expired, cancelled, refund pending) shows the reason instead of a pointless "Try again"; cache version bumped |
| `backend/tests/test_order_expiry.py` | **new**, 40 tests |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_order_expiry.py` | **40 passed** |
| Full backend suite | **474 passed** (434 before + 40 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test` | **61 passed**, 0 failed |
| `node --check` on the changed JavaScript and on the inline scripts of the payment-result, track-order and admin pages | no errors |

The new tests cover: the exact boundary (29:59 stays, 30:00 expires, older expires), a failed attempt never retried, an order with no payment started, COD of any age (also through `reconcile` and `expire_order`), seven kinds of order that must never expire (paid, refund-required, cancelled, confirmed, shipped, delivered, expired) with no Safepay call, stock released once and unchanged by a repeated sweep, Safepay showing the order paid (a sale, not an expiry), Safepay down or unconfigured (left for the next sweep), no lock held during Safepay calls, one failing order not stopping the sweep, expiry racing a payment, a cancel, and a confirmation (all four staged outcomes), a cancel after expiry (400, no second release), `/start` refusing expired and overdue orders (no tracker created), a late verified payment becoming `refund_required` with stock untouched and one notification (return, replayed return, webhook), reconciliation finding a late payment and expiring due orders, `/status` reporting it, tampered signature / amount / state / forged return not marking anything paid, the late-payment e-mail wording, the sweeper starting at once and surviving a failing sweep, and the application registering the sweep.

**Fake database only.** The database used here models rows, stock, a lock flag and a small filter evaluator; races are staged by hooks that change an order between two steps. **Real PostgreSQL row locking, real concurrent workers or processes, and the real Safepay sandbox were NOT tested.** The sweep running inside a started server (`uvicorn`) was also not exercised: the test client does not run the lifespan.

## Deployment requirements
- **No migration.** `status` and `payment_status` are text columns; `expired` fits.
- **Settings** (optional, in `.env`; defaults apply if absent): `ORDER_EXPIRY_MINUTES=30`, `ORDER_EXPIRY_SWEEP_S=60`. I did not edit `.env` or `.env.example`.
- The sweep needs the application process to be running. If it is stopped or the sweep is set to 0, nothing expires except through the lazy checks above, so schedule `python -m scripts.expire_unpaid_orders` (cron / Task Scheduler) in that case.
- Several workers or instances are supported with no extra setup.
- Deploy backend and frontend together (the pages know the new status; cache versions were bumped).
- **Existing data:** unpaid Safepay orders already older than 30 minutes will all expire (and their stock be released) on the first sweep after deployment. Review the count before deploying (`status = 'pending'` and `payment_method = 'safepay'` and `payment_status in ('awaiting','rejected')` and `created_at` older than 30 minutes; not run here).

## Remaining limitations
1. An order stays open until Safepay can be asked about it: while Safepay is down or unconfigured, due orders with a started payment are left unexpired and keep their stock.
2. Expiry is not instant: an order can be up to one sweep interval (60 s) past 30 minutes, and a payment verified in that gap is treated as a sale (the stock is still held for it). After the sweep marks it expired the same payment is flagged for refund.
3. `refund_required` orders still have to be refunded by hand, and there is no "refunded" state.
4. A customer is not e-mailed when their order merely expires (only on a late payment); they see it on the track page.
5. Duplicate Safepay look-ups can happen when two workers reach the same order simultaneously (harmless).
6. Cancelled orders still `awaiting` are re-checked on each admin list load (capped at 10 per load); a cleanup of those is not part of S-4.
7. The 30-minute limit is counted from `created_at`, not from the last payment attempt: a customer who starts paying at minute 29 has one minute.

---

# SAFEPAY FIX: S-5 — THE PAYMENT-RESULT PAGE NO LONGER TRUSTS THE URL (2026-12-14)

**Status: implemented and tested by automated tests; NOT browser-tested; NOT committed or staged.** Only S-5 was done. S-6, S-7, S-8, COD, amounts, credentials, the Safepay return, reconciliation and order-tracking behaviour are unchanged.

## What was inspected first
- **Return flow:** `GET|POST /api/payment/safepay/return` verifies the signature and the payment with Safepay, then redirects to `payment-result.html?status=<success|pending|failed|refund>&order=<id>&message=<text>`. It carries no tracker, phone or e-mail (confirmed by a test). Cancel redirects with `status=cancelled`.
- **The flaw:** `payment-result.html` took `status` straight from that address (`COPY[status]`), so anyone could open `payment-result.html?status=success&order=7` and see "Payment received", whatever the order's real state. Nothing changed on the server, but a customer, or someone showing a screen as proof, could be misled.
- **Existing mechanism to reuse:** `POST /api/payment/safepay/{id}/status` (S-1): needs the order number and the phone in the body, re-checks with Safepay, and is rate limited. `fetchSafepayStatus` already existed in `ordersApi.js` and was unused.

## Behaviour now
| | Before | After |
|---|---|---|
| Source of the verdict | the `?status=` in the URL | the backend's answer only. The URL's `order` only chooses which order to ask about |
| `?status=success` on an unpaid or failed order | "Payment received" with a tick | pending ("not confirmed yet") or failed, no tick |
| Genuine payment | success (from the URL) | success only when the backend says `status = paid`, `payment_status = paid` and the order is not cancelled or expired |
| Pending | one text | "not confirmed yet… do not pay again"; asked again up to 3 times, 3 s apart, only for a shopper just back from Safepay |
| Cancelled at Safepay | from the URL | an order still unpaid is shown "Payment not completed — pay now"; the URL hint can only choose between two honest wordings and can never produce success |
| Expired, cancelled orders | no wording | "Order expired" / "Order cancelled", no pay button |
| Refund required | URL-driven | "Payment received for a closed order… needs to be refunded… Do not pay again" (no claim of a refund); also shown for an old row left "paid" on a cancelled or expired order |
| Missing/invalid order number | page rendered from the URL | neutral: "Unable to verify payment status. Please check your order." |
| Backend or Safepay unavailable, rate limited, or an inconsistent or unrecognised answer | success or failure from the URL | the same neutral message |
| Phone | not needed | taken from this tab's memory (stored when the order was placed or tracked), otherwise the page asks for it; a wrong phone asks again. It is never in a URL |
| Text safety | set with `textContent` | unchanged; the `message=` parameter is no longer shown at all |

## Files modified or created
| File | Change |
|---|---|
| `frontend/pages/payment-result.html` | rewritten script: asks the backend, shows only the verified state, phone prompt, neutral fallback |
| `frontend/assets/js/utils/paymentResult.js` | **new** — pure decision table (`viewFor`, `orderRef`, `shouldRetry`, neutral message), testable without a browser |
| `backend/app/api/payments.py` | `StatusOut` gains `order_status` (additive, so the page can say expired or cancelled); `/status` reports `refund` when a payment is on a cancelled or expired order even if the row still says `paid` |
| `backend/tests/test_payment_result.py` | **new**, 26 tests |
| `frontend/tests/paymentResult.test.mjs` | **new**, 12 tests |
| `backend/tests/test_safepay_access.py` | one assertion updated for the new `order_status` field |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_payment_result.py` | **26 passed** |
| `frontend/tests/paymentResult.test.mjs` | **12 passed** |
| Full backend suite | **500 passed** (474 before + 26 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test` | **73 passed** (61 before + 12 new), 0 failed |
| `node --check` on the page's inline script | no errors |

Coverage: a crafted success URL with an unpaid order and with a failed order (never success); a genuine confirmed payment through the real signed return then `/status` (paid, with both fields agreeing); the customer who paid but never returned (found when asked); pending; expired; cancelled; refund-required for both closed states; an old "paid" row on a closed order (reported as refund); a wrong phone or unknown order (same 404, no state); invalid references; Safepay unreachable or tampered signature, amount or state (never reported paid); a forged or unsigned return (failed, nothing changed); the redirect carrying no tracker, phone, e-mail or key; missing, malformed, other-order or unrecognised answers (neutral message); and a check that the page no longer contains the old URL-driven lookup.

**Not tested:** the page in a real browser (layout, sessionStorage behaviour across the redirect from Safepay's real site, the retry timing), a real Safepay redirect, and real PostgreSQL. Everything above is Node and fake-database tests plus syntax checks.

## Deployment
No migration or setting. Deploy backend and frontend together (the page reads the new `order_status` field and the new module). Old links to the page keep working: the page ignores the `status` and `message` they carry.

## Remaining limitations
1. The phone is remembered per browser tab. If the shopper returns from Safepay in a new tab, in private mode that blocks storage, or on another device, the page asks for the phone once.
2. The neutral message is also what a shopper sees if the server is down at that moment, even when the payment succeeded; the order tracking page and the confirmation e-mail are then the way to check.
3. The URL's `status` is still sent by the backend (unchanged, as asked) and is only used to choose between wording and to decide whether to ask again; it is never trusted.
4. A shopper who cancelled at Safepay and returns sees "not completed — pay now"; the page cannot tell a cancellation from an abandoned payment except by that hint.
5. The page still shows nothing for a payment that is pending at Safepay for a long time beyond the three quick re-checks; reconciliation or the tracking page settles it later.

---

# SAFEPAY FIX: S-6 — WEBHOOK HARDENING (2026-12-14)

**Status: implemented and tested with automated tests; NO real Safepay webhook was delivered and the sandbox was not used; NOT committed or staged.** Only S-6 was done. S-7 and S-8, COD, amounts, credentials and gateway configuration are untouched, and webhooks stay off unless `SAFEPAY_WEBHOOK_SECRET` is set (it is empty in the local `.env`).

## What Safepay's protocol is (established before changing anything)
Sources read: Safepay's developer guide ["Verify HMAC signatures"](https://safepay-docs.netlify.app/developers/webhooks/verify-hmac-signatures) and the source of the official SDK `@sfpy/node-sdk` 3.0.2 (`dist/resources/verify.js`, `Verify.prototype.webhook`), via [unpkg](https://app.unpkg.com/@sfpy/node-sdk@3.0.2/files/dist/resources/verify.js). A second documentation page found by search ([Safepay "Signature"](https://safepaydocs.netlify.app/integrations/webhooks/signature)) redirects to the same site and was not readable separately.

| Question | Established answer |
|---|---|
| Headers Safepay sends | One is documented: `X-SFPY-SIGNATURE` (Node lower-cases it to `x-sfpy-signature`) |
| What is signed | The SDK serialises **only the parsed `body.data`** with `JSON.stringify`, as UTF-8 bytes. The guide's wording ("raw request data… encode it into a JSON string") is ambiguous, so the SDK is what pins it down |
| Algorithm | HMAC-SHA512 keyed with the webhook secret, hex digest (lower case) |
| Raw bytes or canonical form? | A re-serialised form: JSON whitespace in the received body is irrelevant, but key order inside `data` and the JavaScript number formatting matter |
| Timestamp? | **None** is documented or signed. No nonce or event id either |
| Replay guidance? | **None** in the guide. The SDK compares with a plain `===` (not constant time) |
| Duplicates | Not described. The guide says, for key rotation, to keep accepting the previous key for a while |

Because Safepay provides no signed timestamp, **no timestamp validation or replay window was added** (a `Date` or other header is not signed and would be untrustworthy). The replay protection the protocol supports is idempotency, which is how replays are handled.

## What was wrong or weak, and what changed
| Before | After |
|---|---|
| The signed text was written with Python's JSON writer. Numbers differ from JavaScript's: `19000.0` vs `19000`, `1e-07` vs `1e-7`, `1e+16` vs `10000000000000000`. A genuine webhook carrying such a number would be refused. A cross-check against Node found 11 of 33 sample values differ | `safepay.js_stringify` / `js_number` write the JavaScript text exactly (ECMAScript Number::toString, compact, UTF-8 kept, key order preserved). Checked against Node's own `JSON.stringify`: **0 differences in the same 33 values** (they are embedded in the tests as fixed expectations) |
| The signature header was lower-cased and compared as text; a header with a non-ASCII character made the comparison **raise, so the request got HTTP 500** | Compared as bytes with `hmac.compare_digest` (constant time); non-ASCII, uppercase, truncated or wrong-length values are simply invalid (401). A payload that is not valid JSON values (NaN, objects) is invalid too |
| Non-JSON was reported (400) before the signature was looked at | A missing or blank signature is rejected first (401), before the body is parsed |
| The body was read without limit | Capped at 64 KiB (413), whether or not a Content-Length is declared (the stream itself is cut off) |
| The unknown-tracker log line contained the tracker token | The webhook's own log lines contain no tracker, signature or secret |
| Duplicate and replayed deliveries | Already idempotent; now tested: a repeat of a settled order is answered from our own record with **no further call to Safepay**, no second e-mail and no state change, even if the order has since shipped; a late payment on an expired order is flagged once |
| Webhook cannot mark an order paid without Safepay's confirmation | Unchanged and now tested: a correctly signed webhook only names a tracker; `_confirm` asks Safepay, and a webhook that claims `TRACKER_ENDED` for an unpaid tracker, or whose payment has a bad signature, amount or state, changes nothing |

Unchanged on purpose: the endpoint stays off without a secret (404), the response is `{"ok": true, "result": ...}` with no tracker, and the signed return, reconciliation and order-tracking flows.

## Files modified or created
| File | Change |
|---|---|
| `backend/app/services/safepay.py` | `js_number`, `js_stringify`, `webhook_signature`; `verify_webhook` rewritten (bytes, constant time, JavaScript text) |
| `backend/app/api/payments.py` | webhook endpoint: signature header checked first, 64 KiB cap, no tracker in its logs, documented behaviour; `WEBHOOK_MAX_BYTES`, `_read_capped` |
| `backend/tests/test_safepay_webhook.py` | **new**, 56 tests |

## Tests executed (actual results)
| Run | Result |
|---|---|
| `tests/test_safepay_webhook.py` | **56 passed** |
| Full backend suite | **556 passed** (500 before + 56 new), 0 failed, 1 pre-existing warning |
| Frontend `node --test` | **73 passed**, 0 failed |
| Cross-check of the serialiser against Node's `JSON.stringify` | 33 values, 0 differences (done once during development; the same values are fixed in the tests, so the suite does not need Node) |

The tests cover: a valid signature; wrong, missing, blank, wrong-secret, non-ASCII, uppercase and truncated signatures; a modified payload; body whitespace (irrelevant) and key order (signed); `19000.0` read as JavaScript reads it; non-JSON bodies; bodies that are not an object with `data`; an oversized body with and without a Content-Length, and a large legitimate one; webhooks off when unconfigured; a signed webhook that claims payment for an unpaid tracker, and one whose payment has a bad signature, amount or state (nothing changes); an unknown tracker; duplicate and later replays (idempotent, no second Safepay call or e-mail); a replay after a late payment (flagged once); an old date or timestamp header (neither needed nor trusted); no tracker, signature or secret in the logs or response; and the signed return and reconciliation still working. Invalid webhooks are shown to leave status, payment state and reference unchanged and to make no call to Safepay.

**Not tested:** a real Safepay webhook delivery, the Safepay sandbox, real PostgreSQL, or real network behaviour. The shape of a real Safepay event has never been observed here (the handler reads the tracker from `data.tracker` or `data.token`, as before); the tests use synthetic payloads.

## Remaining limitations
1. **No replay window is possible:** Safepay signs no timestamp, so a captured, correctly signed webhook stays acceptable indefinitely. This is harmless by design (a webhook changes nothing without Safepay's own confirmation, and a settled order ignores repeats) but it can still cause one look-up at Safepay per replay for an unsettled order. Anyone who can capture webhooks can also not forge new ones without the secret.
2. **Key rotation is not supported:** Safepay advises accepting the previous webhook key for a while after changing it; this needs a second optional setting, which was not added (configuration was out of scope). During a rotation, webhooks signed with the old key are refused until it is updated, and reconciliation covers the gap.
3. **The real payload field holding the tracker is unconfirmed.** If real events name it differently, webhooks are acknowledged and ignored, and payments are still settled by the signed return and by reconciliation.
4. **Webhooks need a public HTTPS address** to be reachable, so they remain unused locally.
5. The same weakness fixed here also exists in the **signed-return check** (`safepay.verify_signature`): a `sig` with non-ASCII characters raises and gives HTTP 500 instead of "invalid" (no state changes). It is outside S-6 and was not touched.
6. Tracker tokens still appear in some log lines of the shared confirmation code (that is S-7).

---

# FINAL SAFEPAY COMPLETION: S-7, S-8 AND FINAL S-1…S-6 REVIEW (2026-12-14)

> **CORRECTION (added after review; see "Correction record: real-database writes" at the end of this report).** Statements below that the unique index `uq_orders_safepay_reference` was *not yet applied* to the real database were true when written, but are **no longer true**: the index was created in the real development database when the backend was later started for the UC-01 browser test (§ Correction record). Those statements are marked **[superseded]**.

Nothing was staged or committed, no existing uncommitted work was reset or reverted, and no order or payment record was changed. COD, amounts, credentials and gateway configuration are untouched; webhooks remain off while `SAFEPAY_WEBHOOK_SECRET` is empty.

## 1. Execution environment (what was really available)
| | |
|---|---|
| PostgreSQL | **Real PostgreSQL 18.6** on this machine, reached through the application's own `DATABASE_URL` (development database, 20 orders, 293 products). The role is not a superuser and cannot create databases, so the integration tests create a **private throw-away schema** (`it_s8_<random>`) with fresh `orders` and `products` tables, point every connection's `search_path` at it, and drop it afterwards. They never read or write the real tables. Afterwards the real data was re-checked: 20 orders, 293 products, stock total unchanged, and a leftover schema from one aborted run was dropped |
| Safepay | **No sandbox or network.** Safepay is a stand-in that answers from memory |
| Browser | None (Node tests and syntax checks only) |

## 2. Final status of S-1 … S-8
Statuses use your four terms. "Real PostgreSQL" means the new integration suite; "mock" means in-memory fake database.

| # | Finding | Status | Evidence |
|---|---|---|---|
| S-1 | `/start` and `/status` need order number + phone, body only, generic 404, rate limit | **Completed and tested** | 39 mock tests; exercised again in the real-PostgreSQL lifecycle test |
| S-2 | Payment and cancellation of one order | **Completed and tested** | 26 mock tests + 12 repeated races on real PostgreSQL (always `cancelled` + `refund_required`, stock released once) |
| S-3 | No row lock held while calling Safepay | **Completed and tested** | mock lock-flag tests, and on **real PostgreSQL** a probe (`pg_locks`) at every Safepay call in start, return, status, expiry and cancel: no lock held; the probe is itself tested to detect a held lock |
| S-4 | Unpaid Safepay orders expire after 30 minutes | **Completed and tested**, except the background loop running inside a live server, which was not run | 40 mock tests + real PostgreSQL: 4 workers sweeping 20 orders (each expired once, stock released once), repeated expiry, expiry vs cancel, expiry vs payment (12 repeated races, outcomes always one of two consistent states), late payment flagged |
| S-5 | Result page trusts only the backend | **Implemented but not verified in the real environment** (no browser run) | 26 backend + 12 Node tests |
| S-6 | Webhook signature exactly as Safepay signs | **Implemented but not verified in the real environment** (no real webhook ever delivered; real payload shape never seen) | 56 mock tests; serializer cross-checked against Node's `JSON.stringify` |
| S-7 | Payment references, refund states, logs | **Completed and tested**, with two caveats: ~~the unique index is **not yet applied to the real database**~~ **[superseded: the index now EXISTS in the real database, created automatically at backend startup during the UC-01 browser test; see Correction record]**, and there is **no way to record that a refund was made** (partially implemented, see §3) | 30 mock tests + real PostgreSQL index tests |
| S-8 | PostgreSQL concurrency and transactions | **Completed and tested on real PostgreSQL** (isolated schema, concurrent threads); not tested under production load, several server processes, or a deployed pool | 40 real-PostgreSQL tests |

## 3. S-7 — what was done
**Payment references**
- `orders.payment_reference` now has a **database-enforced uniqueness rule for Safepay orders**: partial unique index `uq_orders_safepay_reference` on `payment_reference` where `payment_method = 'safepay' and payment_reference is not null` (model `Order.__table_args__`). Other payment methods and orders without a payment are not restricted.
- **Existing records were checked first (read-only):** 0 duplicate references among all 20 orders, 0 among Safepay orders, so the index can be created. For any database where duplicates do exist, `seed.ensure_order_indexes` **creates nothing, changes no row, and prints a warning** (tested on real PostgreSQL: row count and a hash of all ids and references identical before and after; the index is created once the duplicate is resolved by hand).
- The `start` handler now turns a database refusal (`IntegrityError`) into a clean 502, never handing out a payment link, and re-checks under the lock that a `refund_required` order cannot be re-opened for payment.

**Refund states**
- `refund_required` is the only refund state. It is set only when Safepay verifiably holds a payment for a cancelled or expired order (or a paid order is cancelled). Tests prove nothing in the payment flows (return, webhook, reconcile, start, status, admin payment endpoint, admin status changes, a second cancel, a replayed or rejected result) can change it, and that it cannot become "paid" or "rejected".
- A source scan and e-mail tests assert that **no wording claims a refund was made**: the texts say a refund "needs" to be made, and the system never refunds. The manual refund process in the Safepay dashboard is unchanged.
- **Not implemented (partial):** there is still no state for "the admin has refunded this", so a flagged order stays flagged after it is handled outside the system. Adding one needs a decision about who may record it and what the customer is told, and no refund policy was assumed.

**Sensitive data in logs**
- Searched every log call and every place that writes payment data. Fixed: tracker tokens in about 14 payment log lines (now masked as `track_...ab12` via `safepay.mask_ref`), the NayaPay reference in the admin payment log, and **e-mails**, which printed the Safepay tracker (now they name the order only). Transaction references from Safepay are no longer logged.
- New `app/core/log_redaction.py`, installed at start-up on every log handler and on uvicorn's access log: it removes tracker tokens, `sig=`/`tracker=`/`token=`-style parameters, `sec_` keys, HMAC-length hex digests and the webhook header from **any** log record. This closes two leaks not written by our code: **uvicorn's access log printed `…/return?tracker=…&sig=…` for every payment return**, and **httpx's request log printed `…/order/v1/track_…` for every tracker look-up** (both at the default INFO level).
- Also fixed: a return signature with non-ASCII characters crashed the return with HTTP 500 (found in S-6, outside its scope); it is now just invalid.

## 4. Database migration
- **No manual migration is required**: `ensure_order_indexes()` runs at start-up (called from the application's start-up code beside the existing column helpers), checks for duplicates, and creates the index only if none exist. ~~It has not yet been run against the real database, so the real database has no such index until the application is next started with this code.~~ **[superseded]** It *was* run against the real development database automatically, when the backend was started for the UC-01 browser test. It found no duplicates and created `uq_orders_safepay_reference` (verified read-only afterwards: the index is present in `public.orders`). No manual migration was run by hand.
- To apply it by hand (equivalent SQL): `CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_safepay_reference ON orders (payment_reference) WHERE payment_method = 'safepay' AND payment_reference IS NOT NULL;` To check first: `SELECT payment_reference, count(*) FROM orders WHERE payment_method = 'safepay' AND payment_reference IS NOT NULL GROUP BY 1 HAVING count(*) > 1;` (returned no rows).
- To undo: `DROP INDEX uq_orders_safepay_reference;`. No data is changed either way.

## 5. S-8 — what was reviewed and changed (real PostgreSQL)
**Defects found and fixed**
1. **Deadlock when two orders list the same products in different order.** `create_order` locked products in the shopper's order. A real-PostgreSQL test (8 threads × 6 orders, products A,B and B,A) reproduces `DeadlockDetected` on the old ordering (the test was run against that older ordering as a check and failed with a real deadlock), and passes now: products are locked first in id order. Expiry and admin cancellation also release stock in id order, so they cannot deadlock with each other or with order placement.
2. **A failed statement left the session unusable** for the rest of the loop in `reconcile`; it now rolls back after a failure so the other orders are still processed.

**Verified on real PostgreSQL, with separate sessions in concurrent threads** (all passing; each race test repeated 12 times):
- 12 buyers for the last 3 units: exactly 3 orders, stock 0, no oversell.
- 10 concurrent signed returns, 10 duplicate webhooks, a return and a webhook together: settled once, one e-mail.
- Cancellation racing a confirmed payment: always `cancelled` + `refund_required`, stock released exactly once.
- Expiry racing a payment: always one of two consistent states (sold: `pending`+`paid`, stock held; or `expired`+`refund_required`, stock released once), one notification.
- 4 expiries + 3 cancellations of one order: stock released once. 4 workers sweeping 20 orders: 20 expired, 20 units back, once.
- A late payment on an expired order: flagged, stock untouched, one notification, repeats change nothing.
- A commit failure part-way through an expiry: nothing half-done (status and stock unchanged), and the order can still be expired afterwards.
- Safepay unreachable: no state change, no lock held, recovery works.
- **Evidence the tests can fail:** with the row lock removed (a deliberate experiment, not committed), 15 of 28 race tests fail, so the row locking is what makes them pass.

**Transaction boundaries:** unchanged and now verified: read without lock → ask Safepay without lock → short locked write that re-reads the row and re-checks → commit; e-mails after commit.

**Not added:** a database `CHECK (stock >= 0)`: existing data was not checked for it and stock is already protected by the row locks; it is listed under risks.

## 6. Final S-1 … S-6 regression review (current code, all suites re-run)
| Requirement | Result |
|---|---|
| Payment tracker access needs order + phone | `/start` and `/status` call `authorized_order` (order number + phone in the body); wrong phone and unknown order get one 404; tests green |
| Rate limiting | 10 failed attempts per client in 15 minutes then 429, shared by both routes; green |
| Late payment after cancellation/expiry | flagged `refund_required`, stock untouched, one notification; green, also on real PostgreSQL |
| Unpaid orders expire; stock once | verified incl. real PostgreSQL multi-worker sweeps |
| Result page uses backend status | page asks `/status`; Node and backend tests green; not browser-tested |
| Webhook follows Safepay's protocol | HMAC-SHA512 of `JSON.stringify(body.data)` in `X-SFPY-SIGNATURE`; no timestamp exists, so no replay window |
| Duplicate webhooks idempotent | verified, including 10 concurrent on real PostgreSQL |
| Webhooks cannot mark paid on their own | they only name a tracker; `_confirm` asks Safepay; tests with tampered signature/amount/state |
| No tracker or secret in logs | masked at source and redacted at the handler; tests over the whole lifecycle |

No regression was found. New code added by this task (redaction, unique index, lock ordering) does not change any of those behaviours.

## 7. Test results (actual runs)
| Category | Result |
|---|---|
| Full backend suite, PostgreSQL available | **626 passed, 0 failed, 0 skipped** (1 pre-existing warning) |
| Full backend suite, `ROOMFIT_SKIP_PG_TESTS=1` | 586 passed, 40 skipped |
| of which, automated tests with mocks (fake database, stand-in Safepay, plus the project's other tests) | 586 |
| of which, **real PostgreSQL integration** (`test_postgres_integration.py`) | **40 passed** |
| Real Safepay sandbox | **none run** |
| Frontend `node --test` | **73 passed**, 0 failed |
| Manual / browser | **none run** |

A first run of the integration file hung because my own test left connections open (idle in transaction), blocking the next test's table reset; that was a test bug (fixed: connections are closed; the test engine now also uses lock and idle timeouts so a stuck test fails instead of hanging). That run was killed, which left a schema behind; it was dropped.

## 8. Files changed in this task
| File | Change |
|---|---|
| `backend/app/core/log_redaction.py` | **new** — log redaction filter |
| `backend/app/db/models.py` | unique partial index on Safepay references; accurate status comments |
| `backend/app/db/seed.py` | `ensure_order_indexes` (safe, never changes rows) |
| `backend/app/main.py` | installs redaction; calls `ensure_order_indexes` at start-up |
| `backend/app/api/payments.py` | masked logs; `IntegrityError` and refund re-check in `start`; id-ordered stock locks; rollback in `reconcile` |
| `backend/app/api/orders.py` | products locked in id order in `create_order` |
| `backend/app/api/admin.py` | masked log; id-ordered stock release |
| `backend/app/services/safepay.py` | `mask_ref`; bytes-based signature comparison for the return |
| `backend/app/services/mailer.py` | e-mails no longer contain the Safepay tracker |
| `backend/tests/test_safepay_s7.py` | **new**, 30 tests |
| `backend/tests/test_postgres_integration.py` | **new**, 40 real-PostgreSQL tests |

## 9. Production configuration required before real payments or webhooks
Set in the backend `.env` (never commit values; none are shown here):
1. `SAFEPAY_API_KEY`, `SAFEPAY_SECRET_KEY` — production keys; `SAFEPAY_ENVIRONMENT=production`; and **both** `SAFEPAY_API_BASE` and `SAFEPAY_CHECKOUT_BASE` changed to Safepay's production hosts (nothing checks that they agree with the environment).
2. `SAFEPAY_RETURN_URL` and `SAFEPAY_CANCEL_URL` — public **HTTPS** addresses of this backend (they default to `127.0.0.1`).
3. `SAFEPAY_WEBHOOK_SECRET` — only when a public HTTPS webhook URL is registered in the Safepay dashboard; it stays off while empty. Keep the secret out of logs and Git.
4. `FRONTEND_URL` and `CORS_ORIGINS` — the real site; `frontend/config.js` `API_BASE` is hard-coded to `http://127.0.0.1:8000` and must be changed.
5. `DEBUG=false`; a strong `ADMIN_PASSWORD`; `DATABASE_URL`; SMTP settings if customers are to be e-mailed.
6. `ORDER_EXPIRY_MINUTES` (30) and `ORDER_EXPIRY_SWEEP_S` (60); the application process must be running for the sweep, or schedule `python -m scripts.expire_unpaid_orders` from cron or Task Scheduler.
7. Run the application so that `ensure_order_indexes` can create the index, or apply the SQL in §4.
8. Run one real sandbox payment end to end first, including the return, `/status` and (if enabled) a webhook; that has never been done.

## 10. Remaining risks and limitations
1. **No real Safepay sandbox test exists at all**; every Safepay interaction is simulated, including the payload shape of a real webhook (the tracker is read from `data.tracker` or `data.token`).
2. **No browser test** of the payment-result, track-order, checkout or admin pages.
3. The concurrency evidence is from threads in one process against one PostgreSQL server; it was not run with several server processes or under load.
4. Safepay documents no timestamp, so signed webhooks cannot be age-limited; harmless because they only point at a tracker, but each replay for an unsettled order can cost one look-up. Key rotation (accepting the previous webhook key for a while) is not supported.
5. There is no "refunded" state or admin action; refunds are still made and tracked by hand.
6. **Three old JazzCash orders in the real database are `cancelled` but `paid`** (a payment method that no longer exists). They were not touched; if real money was taken, they need a manual refund decision.
7. ~~The unique index does not yet exist in the real database~~ **[superseded]** The unique index now exists in the real development database (created at backend startup, see Correction record). Any *other* database (a production one) still gets it only when the application first starts against it.
8. No `CHECK (stock >= 0)` and no schema migration tool (Alembic); schema changes still depend on start-up helpers.
9. Expiry needs Safepay to be reachable: with Safepay down, orders with a started payment stay unexpired and hold stock.
10. The in-memory rate limiters (payments, tracking, reviews, admin) reset on restart and are per process.
11. The shared payment-confirmation code still logs masked, not absent, tracker references (by design, for diagnosis).

*End of report — Safepay work complete; awaiting your approval before any other work.*


---

# UC-06 ADD TO CART AND QUANTITY MANAGEMENT — IMPLEMENTATION RESULT

**Status: Completed and tested** (browser-checked in Edge against a *mocked* API; not against the real backend or database).
Scope note: the "detailed UC-06 instructions" from an earlier message were not recoverable after the context was compacted, so the scope used is the UC-06 plan in §F of this report. Nothing else was started. Safepay and payment code were not touched. Nothing was staged or committed.

## What changed
| Gap in §F | Fix |
|---|---|
| No quantity on cart items | `cart.js` stores `quantity`; adding an item already in the cart raises its quantity (before: ignored) |
| Product-page stepper never reached the cart | Stepper value is passed to `cart.add(product, qty)`; stepper stops at stock (and a ceiling of 20) |
| No stock block on the detail page | Stock line ("In stock" / "Only N left" / "Out of stock"); Add to Cart and Buy Now disabled when sold out |
| No quantity update in drawer/checkout | − / + steppers and remove button in the cart drawer and checkout "Your cart" step; capped at stock; "Only N in stock" note |
| Totals ignored quantity | Drawer, checkout summary, review and button totals use `price × quantity`; badge shows total units |
| Old saved carts | `srm_cart` entries without a quantity load as 1 |
| Backend silently turned quantity 0/negative into 1 | `OrderItemIn.quantity` is now 1–100; otherwise HTTP 422. Stock check and pricing unchanged (server still decides the price and refuses over-stock with 409) |

Files: new `frontend/assets/js/utils/cartLogic.js` (pure rules); changed `components/cart.js`, `components/navbar.js`, `components/productCard.js`, `pages/productDetailPage.js`, `pages/checkoutPage.js`, CSS (`main.css`, `checkout.css`, `product-detail.css`), `backend/app/api/orders.py` (quantity bounds only).
Cart pages that add several products at once (room view, scanner) still add one unit each and carry no stock figure, so they cap at 20 and the server remains the stock authority.

## Tests actually run
- Backend full suite (real PostgreSQL available): **636 passed, 0 failed** (626 before + 10 new in `tests/test_cart_quantity.py`: quantity pricing, stock decrement, exact-stock, over-stock 409 with no change, duplicate lines, quantity 0/-1/101/10^9 refused, default 1, price from DB).
- Frontend `node --test`: **90 passed, 0 failed** (73 before + 11 in `cartLogic.test.mjs` + 6 in `cart.test.mjs`, which runs `cart.js` on a stand-in localStorage: persistence, migration of old carts, events, corrupt storage).
- Edge smoke run (Playwright, mocked API): stock line shown; stepper stopped at 3 of 3; add stored quantity 3; badge 3; drawer total Rs. 135,000 with + disabled; − gave 2 / Rs. 90,000; checkout showed the same and + restored 3; removing the last item showed the empty state; sold-out product showed "Out of stock" with both buttons disabled.
- Not run: the real backend with a real browser order, mobile layouts, other browsers.

## Remaining limits
- Cart is still browser-only (no server cart; guest design).
- Stock shown in the cart is the figure saved when the item was added, so it can be stale. The server re-checks at order time and returns a clear 409 message.
- The checkout page reloads to show its empty state when the last line is removed.


---

# UC-01 VIEW PRODUCT DETAILS — IMPLEMENTATION RESULT

**Final status: Completed and tested.** Verified with unit tests, a mocked-API browser run **and** a browser run against the real backend. **[CORRECTED: this run was NOT read-only. Starting the backend against the real development database triggered the S-4 expiry sweep and the S-7 index creation, which wrote to that database; see Correction record.]** Nothing was staged or committed; no payment, Safepay or COD code was touched; thesis/SRS/SDD/UML/slides untouched.

## Checked first (not assumed)
Already correct and left alone: name, image, category, price, style/material/colour, dimensions all come from `GET /api/products/{id}` (nothing hardcoded); hidden products already return 404; listing cards, navbar search results, scanner/room-view recommendations all link to `product-detail.html?id=<id>`; stock on the page (shown since UC-06).

## Previously missing or defective
1. **Backend-down looked like "Product not found."** `fetchProductById` swallowed every error and returned null, so the page's "Failed to load product" message could never appear. Fixed: null only for 404/422; other failures are thrown.
2. **Not-found was a dead-end line of text** (SRS A1 asks to return to the catalogue). Now a clear "This product isn't available" panel, a button, and an automatic redirect to the catalogue after 5 s. Not done when the server is merely unreachable (shows a retry button instead).
3. **Invalid ids** (`abc`, `0`, `1e3`, huge numbers, missing) were sent to the server. Now rejected in the browser without a request (`parseProductId`).
4. **Backend integer overflow:** an id above 2,147,483,647 would reach PostgreSQL ("integer out of range", HTTP 500). Now a clean 404 (`products.py`).
5. **Missing stock figure:** the page used to treat it as available; it now offers purchase only on a real stock figure ("Availability unavailable", buttons disabled).
6. Stock rules are in one tested place (`stockState`) shared by the message, buttons and quantity stepper, which agree with the UC-06 cart limit (checked for 0, 1, 3, 5, 6, 20, 21, 500).

## Modified files
New: `frontend/assets/js/utils/productView.js`, `frontend/tests/productView.test.mjs`, `backend/tests/test_product_detail.py`.
Changed: `frontend/assets/js/pages/productDetailPage.js`, `frontend/assets/js/api/productsApi.js`, `frontend/assets/css/product-detail.css`, `backend/app/api/products.py` (id range check only).

## Test results (all actually run)
- Backend full suite (real PostgreSQL available): **652 passed, 0 failed** (636 + 16 new).
- Frontend `node --test`: **96 passed, 0 failed** (90 + 6 new; 6 tests inside `productView.test.mjs` cover ids, stock messages, buy-only-on-real-stock, UC-06 agreement, failure outcomes, and `fetchProductById` against stubbed responses).
- **Real backend + Edge** (backend started by me on :8000 against the real development database; `/api/events` was blocked so no interaction rows were written, **but the backend's own startup tasks did write to the database: see Correction record**; the page requests themselves were read-only): product 35 showed name, price, category, image from the API; "In stock", buttons enabled; stepper stopped at the real stock (8); add stored quantity 8; listing click navigated to the detail page; related products shown; nonexistent id 99999, id 0, `abc`, a 20-digit id and a missing id all gave the not-available panel; id 99999 redirected to the catalogue. No page errors.
- **Mocked API + Edge** (page logic only, *not* the real backend): out of stock (message, both buttons disabled, a forced click adds nothing and does not navigate); "Only 2 left" with stepper stop at 2 and Buy Now carrying quantity 2 to checkout; in stock 50; a 404 (deleted/hidden); backend unreachable (error with Try again, no redirect).
- Servers I started were stopped afterwards. ~~Real database data was not modified.~~ **[CORRECTED]** Real database data **was** modified by the backend's startup tasks: orders #17 and #20 were expired and 8 reserved stock units restored, and the unique index was created. See Correction record.

## Remaining limitations
- The real database currently has **no sold-out or low-stock products**, so those two states were verified only against the mocked API and unit tests, not on real data (I did not alter real stock).
- No `description` column exists: the description text is still generated in the browser from the product's fields. The "Finish" swatches remain decorative (not stored or ordered).
- Stock is read when the page loads; it is not live. The server re-checks at order time.
- A hidden product reads as 404 ("not available"); the page cannot tell hidden from deleted.
- Mobile layouts and browsers other than Edge were not tested.


---

# UC-14 GENERATE RECEIPT — IMPLEMENTATION RESULT

**Final status: Completed and tested**, with the limitations below. Nothing staged or committed. Safepay payment logic, COD rules, order creation and prices were not changed. Thesis/SRS/SDD/UML/slides untouched.

## Previous gaps (checked in the code first)
There was no receipt: only an on-screen "Order placed" box that disappeared on navigation, best-effort e-mails (SMTP is unconfigured here), and the public tracking card (status and items, no date, no customer or delivery details, no printable view). The order row, however, already stored everything a receipt needs: item name/unit price/quantity snapshot, `total_amount`, customer and address, payment method/status, `created_at`.

## Design decision (needs your awareness)
The SRS says receipts are "stored". I did **not** add a table: the order row is already the permanent, price-frozen record, and a second copy could only drift from it. The receipt is built from that row on every request, so it is always available again and can never reflect current product prices (the receipt code does not read the product table; a test enforces this). The receipt number `RF-000123` is derived from the order id, so it is permanent without extra storage. If you want a separately stored snapshot (e.g. for audit), that is a small follow-up needing a decision.

## Implemented behaviour
- **Endpoint:** `POST /api/orders/{id}/receipt` with `{phone}` in the body. Same proof as tracking and the Safepay routes (`authorized_order`): order number AND phone, one identical 404 for missing order and wrong phone, 400 for an impossible phone, shared failed-attempt limit (429). A Safepay payment made but not yet returned from is settled first, so the receipt is not stale. The phone never appears in a URL.
- **Content:** receipt number, order number, date, order status, each line with quantity, unit price and amount, subtotal, total (the stored total), customer name/email/phone, delivery address (or "Not recorded"), payment method and status. **Not included:** the Safepay tracker/payment reference, other customers' data.
- **Subtotal/discount/delivery:** the store has no discount or delivery-charge feature, so none is shown or invented. If an older row's stored total differs from the sum of its lines, the receipt shows "Other adjustments (as recorded)" instead of hiding it.
- **Payment truthfulness (one function, tested on 19 combinations):**
  | Situation | Shown |
  |---|---|
  | Safepay paid, order live | "Paid via Safepay" — the only case titled **Payment receipt** |
  | Safepay awaiting / failed | "Awaiting payment — not paid yet" / "Payment failed — not paid", "not proof of payment" |
  | Safepay unpaid on cancelled/expired order | "Not paid — order cancelled/expired" |
  | Safepay paid but order cancelled/expired, or `refund_required` | "Payment received, but the order was cancelled. A refund is being arranged — please contact us", "not a valid proof of purchase"; never "paid", never claims a refund was made |
  | COD (any order status incl. delivered) | "Cash on Delivery — to be paid when the order is delivered", "Payment has not been collected yet" (the system never records cash collection, so it never says paid) |
  | Retired methods (paid + cancelled legacy rows) | same refund-pending wording |
- **Frontend:** `pages/receipt.html?order=<id>`; asks for the phone unless this tab just placed/tracked the order (kept in sessionStorage, never in the URL); invalid ids make no request; wrong phone / unknown order give one message; server down gives a retry. "Print / save as PDF" uses the browser print dialog; print stylesheet shows only the receipt on white. Links: "View receipt" on the order confirmation, on the tracking card and on the payment-result page.

## Modified files
New: `backend/app/services/receipt.py`, `backend/tests/test_receipt.py`, `frontend/pages/receipt.html`, `frontend/assets/js/pages/receiptPage.js`, `frontend/assets/js/utils/receiptView.js`, `frontend/assets/css/receipt.css`, `frontend/tests/receiptView.test.mjs`.
Changed: `backend/app/api/orders.py` (new route + imports only), `backend/tests/test_postgres_integration.py` (4 receipt tests appended), `frontend/config.js` (route), `frontend/assets/js/api/ordersApi.js` (`fetchReceipt`), `frontend/assets/js/pages/checkoutPage.js` (receipt link, remember phone for this tab), `frontend/pages/track-order.html` and `frontend/pages/payment-result.html` (links).

## Test results (all actually run)
- **Backend full suite with real PostgreSQL: 696 passed, 0 failed.** Without PostgreSQL (`ROOMFIT_SKIP_PG_TESTS=1`): 652 passed, 44 skipped.
  - *Mocked (in-memory) — 40 new in `test_receipt.py`:* content, totals, repeatable output, no product-table access, mismatch shown, no secrets/other customer, quantity default, 19 payment-state combinations, titles, no refund claims, settle-before-build, wrong phone = missing order, out-of-range/non-numeric ids, bad bodies, attempt limit, GET cannot carry the phone, tracking regression.
  - *Real PostgreSQL (private throw-away schema) — 4 new:* COD order placed through `/api/orders` then receipt retrieved, unchanged after the product's price and name were changed; Safepay awaiting → pending → paid (fake gateway) → cancelled-after-paid; expired and failed orders never "paid"; receipts private per phone.
- **Frontend `node --test`: 103 passed, 0 failed** (7 new: escaping, content, payment wording/styling, adjustments, no invented rows, missing address/date, no payment reference leak).
- **Browser (Edge) against the real backend**, running on a **private schema in the real PostgreSQL** with seeded test orders — no real customer order was created or changed: all four payment states rendered correctly; tracker token never in the page; items/quantities/unit prices/totals/customer/address correct; re-opened in a brand-new browser session with the phone; wrong phone, other customer's order, unknown order → one message, no leak; `abc` and `0` ids make no request; print media hides nav and buttons (PDF generated, ~140 KB); print button calls `window.print`; no horizontal overflow at 375 px; a real COD order placed through the checkout UI → "View receipt" opened without asking for the phone, total Rs. 45,000, no phone in the URL; tracking → receipt link works. No page errors. Schema dropped afterwards; servers I started were stopped.
- Real public database: 20 orders before and after (newest dated 2026-12-10), nothing created. (Its product stock total now reads 2919 against 2911 recorded earlier. **[Explained afterwards]** The 8-unit difference was caused by the UC-01 real-backend run, not by UC-14; see Correction record.)
- **Not done:** a real Safepay sandbox payment's receipt (no live sandbox payment was made, so "paid" was shown only for orders set to paid in the test database or the fake gateway); mobile/real-printer output; browsers other than Edge; the PDF was generated but not visually inspected.

## Remaining limitations
- Receipt is rebuilt from the order, not a separately stored document; no downloadable PDF file generated server-side (print-to-PDF only).
- No discount or delivery charge exists in the system (UC-12 is not implemented), so none appears.
- Orders from before item snapshots carried unit prices cannot be reconstructed beyond what the row stores.
- E-mails are unchanged (no receipt attachment); SMTP is unconfigured here.
- A customer must know the phone used at checkout; there is no account-based order history.


---

# Correction record: real-database writes during the UC-01 browser test (2026-12-14)

Added after a read-only investigation of an 8-unit stock difference. It corrects the UC-01 and S-7 sections above; every other finding in this report is unchanged.

## What happened
- For the UC-01 browser test I started the backend (`uvicorn app.main:app`) with the normal `DATABASE_URL`, i.e. against the **real development database**, and described the run as read-only.
- Starting the backend runs two things that write to the database:
  1. **The S-4 expiry sweep**, which runs once at startup and then every 60 s. It expires unpaid Safepay orders older than 30 minutes and puts their reserved stock back (after asking the Safepay **sandbox** about each order's tracker, a read request).
  2. **`ensure_order_indexes()` (S-7)**, which creates `uq_orders_safepay_reference` when no duplicate payment references exist.
- Both did exactly what they are designed to do, but both are writes to real data, and neither had been approved for that database.

## Evidence
| Item | Evidence |
|---|---|
| Stock totals | Both figures were `sum(stock)` over all 293 rows of `public.products`: **2911** at 20:21 UTC (end of S-7/S-8 work) and **2919** at 20:47 UTC. Same query, same row count, no hidden products. |
| Cause of the +8 | Backend log of the UC-01 run (01:33 local = 20:33 UTC, between the two checks): *"Order #17 expired unpaid after 30 min — stock restored: Raised Platform Queen Bed +1, Wide Wood Dresser +1, Hourglass Marble-Top Nightstand +1"* (3 units) and *"Order #20 expired unpaid after 30 min — stock restored: Natural Wood Minimalist Bed +1, Executive Desk With Five Drawers +1, High-Gloss Three-Drawer Dressing Table +1, Geometric Metal-Frame Bookcase +1, White And Oak Nightstand +1"* (5 units), then *"Order expiry sweep: {'expired': 2, …}"*. **3 + 5 = 8; 2911 + 8 = 2919.** |
| Orders now | Read-only query: orders #17 and #20 are `safepay` / `awaiting` / **`expired`** (placed 2026-12-09 and 2026-12-10, never paid); 20 orders in total, none created or deleted; by status: 10 cancelled, 4 confirmed, 2 delivered, 2 expired, 2 pending. |
| Index | `uq_orders_safepay_reference` is present on `public.orders` (read-only `pg_indexes` query), definition as designed (partial unique index on `payment_reference` for Safepay orders). |
| Not the cause | The PostgreSQL integration tests and the UC-14 browser run used throw-away schemas (dropped afterwards, none left); the UC-14 backend log shows its sweep only expired a seeded *test* order inside the private schema; UC-06 used a mocked API; no order was created. |

## Effect on earlier statements
- **UC-01** ("read-only", "real database data was not modified"): **wrong**, corrected above. Page requests were read-only; the backend's startup tasks were not.
- **S-7** ("index not yet applied to the real database"): true when written, **superseded**. The index now exists in the real development database.
- **S-4** ("background loop running inside a live server not run"): the startup sweep has now run once inside a live server, against the real development database; its effect is the two expiries above. The S-4 row above was not otherwise changed.
- **UC-14** note about the unexplained 2919: now explained.

## Consequence for the data
No repair is needed: stock was restored exactly once per expired order and no order was lost. Orders #17 and #20 were unpaid for days and were due to expire under the 30-minute rule. They were **not** reset to `pending` (that would need separate approval).

## Testing-process failure and new rule
**Failure:** I called a run "read-only" without checking what starting the backend itself does, and I used the real database for a browser test that did not need it.
**Rule from now on:** any browser or backend run that starts the application must use an **isolated temporary database or schema** (as the UC-14 test did: a throw-away schema in the same PostgreSQL server selected with `search_path`, seeded with test data and dropped afterwards), never the real development database. A run against the real database needs explicit approval first and must be reported as a write run. Read-only checks of the real database are done with direct read-only queries, not by starting the application. The rule is also saved in the assistant's project memory.


---

# UC-08 MANAGE FAVORITES — IMPLEMENTATION RESULT

**Final status: Completed and tested** (frontend-only feature; browser-tested on Edge against the real backend running on an isolated throw-away schema). Nothing staged or committed. No backend, Safepay, COD, UC-06/UC-01/UC-14 behaviour was changed. Thesis/SRS/SDD/UML/slides untouched.

## Previous state
Nothing existed: `grep` for favourite/wishlist over the frontend and backend code returned no hits (§ UC-08 above). It appeared only in the SRS/thesis.

## Persistence mechanism (decision)
Browser `localStorage` key `srm_favorites`: a list of product ids, exactly like the cart (`srm_cart`). The project has no accounts, so a server-side list would need an identity to attach to; none was added. Consequences: favourites survive refresh and browser restart (tested), are private to that browser, do **not** follow the shopper to another browser/device, and are lost if the browser's site data is cleared. Only ids are stored; name, price, image and stock are read from the server each time the list is shown, so a favourite never shows a stale price. No backend endpoint or table was added.

## Implemented behaviour
- **Add / remove:** a heart on every product card (home, shop, favourites page, related items, scanner results) and a "Save to favorites" button on the product detail page. Clicking the heart on a card does not follow the card's link.
- **No duplicates:** ids are normalised (string "7" = 7; invalid ids dropped; duplicates removed) on every read and write; a second add changes nothing and fires no event.
- **Sync:** one "favorites:changed" event updates every heart, the navbar heart count and the favourites page; a change made in another tab also arrives (browser `storage` event).
- **Favourites page** `pages/favorites.html` (navbar heart link): a card for each saved product (current price, stock, working Add to Cart), live removal without re-fetching.
- **Deleted/unavailable:** each saved id is asked of the server (`fetchProductById`): a 404 (deleted or hidden) shows "A saved product is no longer available" with a Remove button; a server that cannot be reached is **not** treated as "deleted": the page says the items could not be loaded, keeps them saved, and offers Try again. A sold-out product stays a valid favourite and shows "Out of stock" with Add to Cart disabled.
- **Empty state:** "No favorites yet", a hint and a "Browse products" link to the catalogue.
- **Cart independence:** favourites and the cart use separate storage; adding/removing/clearing the cart (including after an order) never changes favourites and the reverse (unit-tested and browser-tested).
- **Limits and safety:** at most 100 favourites (bounded requests; a clear message when full); blocked storage is reported instead of pretending to save; damaged storage reads as empty; all text escaped.

## Modified files
New: `frontend/assets/js/utils/favoritesLogic.js`, `frontend/assets/js/components/favorites.js`, `frontend/assets/js/pages/favoritesPage.js`, `frontend/pages/favorites.html`, `frontend/tests/favorites.test.mjs`, `frontend/tests/favoritesStore.test.mjs`, `frontend/tests/favoritesCard.test.mjs`.
Changed: `frontend/assets/js/components/productCard.js` (heart on card, wiring), `frontend/assets/js/components/navbar.js` (heart link + count), `frontend/assets/js/pages/productDetailPage.js` (button + wiring), `frontend/assets/css/main.css` (heart styles; `main.css?v=30` bumped to `?v=31` in the 12 HTML pages that load it, so browsers fetch the new styles).

## Test results (all actually run)
- **Backend full suite: 696 passed, 0 failed** (unchanged: no backend code was touched; this is the regression run).
- **Frontend `node --test`: 117 passed, 0 failed** (103 before + 14 new): id validation, normalisation, add/remove/toggle, duplicate prevention, cap, available/gone/unknown classification; the browser store on a stand-in localStorage (persistence via a fresh module load, event firing, damaged and blocked storage, cart independence = UC-06 regression); product card heart state and escaping.
- **Browser (Edge), real backend on an isolated private schema** in the real PostgreSQL, 4 test products, persistent browser profile (29 checks, all passed): hearts on all cards; adding does not navigate; navbar count; refresh persistence; detail page ↔ listing synchronisation both ways; another tab's change arriving live; favourites page content and filled hearts; Add to Cart from the favourites page; favourite kept when the cart item is removed; live removal; empty state and catalogue link; sold-out favourite (Out of stock, button disabled); a hidden product and a never-existing id shown as "no longer available" and removable; backend unreachable → "could not be loaded", nothing deleted; persistence across a full browser restart; damaged storage → empty state; hearts on the home page; 375 px mobile layout without horizontal overflow; a real COD order placed through checkout leaves favourites untouched; no page errors.
- **Real development database:** the application was **not** started against it. The throw-away schema was dropped; read-only checks afterwards: 20 orders (same statuses as after the earlier correction), 293 products, stock total 2919 (unchanged), 0 leftover test schemas. Servers I started were stopped.

## Remaining limitations
- Per-browser only (no cross-device sync, lost if site data is cleared) because the project has no accounts.
- Favourites are not exposed to the backend (no admin or analytics view of them).
- The page asks the server once per saved product (at most 100); a bulk-lookup endpoint would be needed to make that one request. Not added (no backend functionality invented).
- Only Edge and one mobile width were tested; screen-reader behaviour was not tested beyond the labels and `aria-pressed` states.


---

# UC-12 APPLY DISCOUNT — REQUIREMENTS ANALYSIS (2026-12-14)

**Status at the time of this analysis: NOT IMPLEMENTED — PENDING REQUIREMENTS APPROVAL (superseded: rules were approved and UC-12 was then implemented, see "UC-12 IMPLEMENTATION RESULT" at the end of this report).** This section is analysis only. No application code, database, test, order, price calculation, Safepay, COD or other use case was changed. Nothing staged or committed; the application was not started. Sources read: the SRS 1.2 (§3.2.12 and the FR list), SDD 1.2, Thesis v1.0 and v1.1, the ER diagram, the Roman-Urdu system guide, and the code (`orders.py`, `payments.py`, `receipt.py`, `models.py`, `mailer.py`, `admin.py`, checkout and cart frontend) plus the earlier audit.

## 1. What the project documents say about UC-12
The entire definition is one use-case table, identical in the SRS (Table 3.12) and the thesis (Table 3.12):

| Field | Text |
|---|---|
| Name / actor | UC-12 Apply Discount / User |
| Description | "Allow the user to apply a valid discount coupon before payment." |
| Precondition | "Checkout is in progress." |
| Trigger | "User enters a coupon code." |
| Normal flow | 1. User enters coupon. 2. System validates coupon. 3. Discounts are calculated. 4. Updated total is displayed. |
| Postcondition | "Discount is applied if valid." |
| Alternative flow A1 | "Invalid Coupon: System displays an invalid coupon message." |

Other mentions (none add rules): the thesis use-case overview lists "apply discounts"; thesis §4 says "a Discount can be applied to products" and that the discount entity is "planned for the next iteration"; the thesis status tables say **"UC-12 Apply Discount — Planned / Not implemented"**; the future-work paragraph says "the planned discount and receipt functions can be completed". The SDD has **no** mention of discounts. The SRS has **no functional requirement** (FR-nn) for discounts and none of its quality requirements mention them. The final ER diagram (`ER_Diagram_Final.png`) has no discount or coupon table. Only the *original* thesis ERD text mentions a "Discount" entity, with no attributes.

## 2. What exists in the code
**Nothing.** No discount/coupon model, table, column, route, validation, UI field, e-mail wording or test (the only "promo" in the project is the unrelated home-page scanner banner). The order total is computed in one place only: `orders.py` `create_order`, `total += product.price * qty` from database prices under row locks, stored as `Order.total_amount`. Everything else reads that stored total: Safepay (`payments.py` uses `order.total_amount` for the payment amount and to verify the paid amount), the order e-mails, tracking, the admin list and revenue (`sum(total_amount)`), and the UC-14 receipt (which already shows "Other adjustments (as recorded)" if a stored total differs from the sum of its lines, and otherwise no discount row). The browser cart total is display-only.

## 3. What is missing
Everything: where codes come from and how they are defined, a coupon field at checkout, server-side validation and calculation, storage of what was applied, usage accounting, an administrator way to manage codes, receipt/e-mail wording, and tests.

## 4. Business rules explicitly defined by the requirements
Only these, and nothing more:
1. A coupon is a **code the user types** during checkout, before payment.
2. The **system validates** the code; an invalid code gives an **"invalid coupon" message** (A1).
3. If valid, the **discount is calculated** and the **updated total is shown**.
4. The discount is applied only if the code is valid.

## 5. Rules NOT defined anywhere (I will not invent them) — decisions I need from you
| # | Decision | Options / what it affects |
|---|---|---|
| D1 | **Discount type** | percentage, fixed rupee amount, or both |
| D2 | **Values** of the actual codes | e.g. none exist; the project has no sample code. I will not choose any |
| D3 | **Who creates and manages codes** | (a) rows added directly in the database / a seed script (smallest); (b) an admin screen to create, disable and list codes (more work, reuses the existing admin) |
| D4 | **Code format** | case-insensitive? length/characters? trimmed? |
| D5 | **Validity** | none, or a start/end date per code (the SRS only says "valid"); time zone |
| D6 | **Minimum purchase** | none, or an amount |
| D7 | **Maximum discount** | none, or a cap (a percentage on a large order can be large) |
| D8 | **Usage limits** | unlimited, a global limit per code, and/or per customer. *Per-customer is weak with guest checkout (phone/e-mail are typed, not verified)* |
| D9 | **Eligibility** | all products, or by category/product (note: the cart can mix them) |
| D10 | **Stacking** | one code per order (assumed by "enters a coupon") or several |
| D11 | **Rounding** | whole rupees (prices are whole rupees; Safepay amount is checked against the stored total) and which way to round a percentage |
| D12 | **Lowest allowed total** | a code that makes the total 0 (100% or a large fixed amount) cannot be paid through Safepay; either refuse it, or set a floor |
| D13 | **Cancelled/expired orders and usage** | if D8 limits exist: does a cancelled/expired/unpaid order give the use back? |
| D14 | **Error wording** | the SRS has one message ("invalid coupon"). One generic message for unknown/expired/used-up/ineligible codes is safer (does not reveal which codes exist) but tells the shopper less; your choice |
| D15 | **Refunds** | a paid, discounted order that is cancelled is refunded by hand at the amount actually paid (the stored discounted total); confirm this is intended |
| D16 | **Documentation** | the SRS/thesis only say "valid coupon"; whether they are later amended to match the decisions is yours (I will not edit them) |

## 6. Smallest safe implementation (proposal, to be built only after you approve D1–D16)
Server decides, browser only displays.
1. **Data:** a small `discount_codes` table holding only the approved fields (at minimum code, type, value, active flag; dates/limits only if you approve them). The `orders` table gets two nullable columns, `discount_code` and `discount_amount`, so what was applied is **stored with the order** and never recomputed (the same principle as UC-14). Existing orders are untouched (null = no discount). Added with the existing safe, additive start-up column helpers; no data rewritten.
2. **Calculation:** one pure, unit-tested function computes the discount from the **database** subtotal (never from prices or amounts sent by the browser), and is used by both the preview and `create_order`, inside the existing product-lock transaction, so the preview can never disagree with the order. `total_amount = subtotal − discount`, stored once.
3. **API:** an optional `discount_code` on order creation; a preview endpoint that validates a code against the cart and returns the discount and new total (rate-limited like order lookups so codes cannot be guessed; one generic invalid message unless you decide otherwise).
4. **Frontend:** a code field and "Apply" button in the checkout (cart/review step) showing the discount line and the updated total; the order summary, confirmation and review use the server's figures; an invalid code shows the A1 message and changes nothing.
5. **Receipt/e-mail/tracking:** the receipt gets a "Discount (CODE)" line from the stored values (the "Other adjustments" fallback stays for old rows); order e-mails may show the discount line.
6. **Tests:** pure calculation (each approved rule, rounding, floor), order creation with/without code, invalid code, price manipulation attempts, stored values, receipt, concurrency of any usage limit on the isolated PostgreSQL schema, plus the full regression suites. Browser test only against an isolated schema.

## 7. Effects on other parts
| Area | Effect |
|---|---|
| **Order totals** | `total_amount` becomes the discounted amount; subtotal is `Σ price × quantity` as today. Historical orders unchanged. |
| **Checkout** | one new optional field/step display; the existing "total" shown must come from the server's preview, not the browser's sum. |
| **COD** | no payment logic changes: the amount due on delivery is the discounted `total_amount`. COD rules (status `cod`, never "paid") unchanged. |
| **Safepay** | **no change to payment code is needed**: it already creates the payment from `order.total_amount` and verifies the paid amount against it, so a stored discounted total flows through; this must be proven by tests (create, return, webhook, reconcile with a discounted order). Zero totals are the one hazard (D12). Safepay security work (S-1…S-8) is not to be touched. |
| **Receipts (UC-14)** | small, additive: a discount row from stored values; subtotal and total semantics stay. |
| **Admin / revenue** | revenue = `sum(total_amount)` becomes revenue after discounts (correct as money received); the admin order list could show the code. |
| **Cancellation / expiry / refunds** | stock logic unchanged; a refund is for the stored discounted total (D15); usage give-back only if D8 limits exist (D13). |
| **Cart (UC-06), Product page (UC-01), Favorites (UC-08)** | untouched. |
| **Risk** | the main risks are rule ambiguity (above), code guessing (needs the rate limit), and totals that disagree between preview and order (avoided by one shared function). |

## 8. Status and next step
**UC-12: NOT IMPLEMENTED — PENDING REQUIREMENTS APPROVAL.** Please answer D1–D16 (or tell me to apply the simplest choice for any you do not care about, naming it). Until then nothing will be built, and I will not begin UC-05 or any other use case.


---

# UC-12 APPLY DISCOUNT — IMPLEMENTATION RESULT

**Final status: Implemented and tested.** Verified by unit/fake-database tests, real-PostgreSQL integration tests (isolated schema) and a browser run on Edge against the real backend running on an isolated schema. **Not verified:** a real Safepay sandbox payment of a discounted order (none was made, as instructed; Safepay was proven with the fake gateway on real PostgreSQL), real e-mail delivery (SMTP is unconfigured; e-mail text was verified by building the messages).

## Approved rules and where each is implemented
| # | Rule | Implementation |
|---|---|---|
| 1-2 | Percent and fixed; type and value per coupon in the database | `coupons.discount_type` (`percent`/`fixed`), `coupons.value` NUMERIC(12,2) |
| 3 | Managed in the database, no admin dashboard | none built; rows are inserted with SQL (template below) |
| 4-5 | Case-insensitive; 3-32 letters/digits/hyphens | `services/coupons.normalize_code` (trim, validate, upper-case); stored upper-case; DB CHECK `code ~ '^[A-Z0-9-]{3,32}$'` |
| 6, 7, 9, 10, 14 | No expiry, minimum purchase, usage limits, eligibility rules; no usage restoration | none of these exist in the code or table (only `is_active`, see note) |
| 8, 13 | Discount ≤ subtotal; payable ≥ Rs. 1 | `compute_discount` caps at `max(subtotal − 1, 0)`, so a total can never be below Rs. 1 (a subtotal of Rs. 1 or less gets no discount) |
| 11 | One coupon per order | the order has one `discount_code` string; a list is refused (422) and "A B" / "A,B" are invalid; the UI replaces the field with the applied line |
| 12 | Decimal, two places | `Decimal` throughout, `ROUND_HALF_UP` (12.5% of 100.04 = 12.51, not 12.50) |
| 15 | One generic message | "Invalid coupon code" for malformed, unknown, switched-off and failed-at-order-time codes (HTTP 400) |
| 16 | Refund the actual amount paid; no automatic refund | the stored total is the discounted amount, so a Safepay payment is checked, and a refund flagged, at that amount; receipt and e-mails say "Amount to be refunded ... the amount actually paid. It has not been refunded yet" and never that a refund was made |

*Note on `is_active`:* an on/off flag is the only column beyond what the rules strictly name. It lets a code be switched off in the database without deleting it; it is not a new business rule. Remove it if you prefer.

## Database model and migration
- **New table `coupons`**: `id`, `code` (unique, upper-case, ≤ 32), `discount_type`, `value` NUMERIC(12,2), `is_active` (default true), `created_at`. CHECK constraints in the database itself: code format, type in (`percent`,`fixed`), value > 0, percent ≤ 100 (tested: lower-case, too short/long, spaces, 150%, 0, negative, unknown type and duplicate codes are refused by PostgreSQL).
- **`orders` gets two nullable columns**: `discount_code` VARCHAR(32), `discount_amount` NUMERIC(12,2). `total_amount` is unchanged in meaning: it is the payable amount (after the discount); every reader (Safepay, e-mails, tracking, revenue) already used it.
- **Migration**: automatic and additive, like the earlier columns. `seed.ensure_order_columns()` adds the two columns on startup (idempotent, no row touched; tested on an orders table created without them and holding a row: row and total unchanged, columns NULL); the new table is created by `create_all`. Existing orders keep NULL and their exact totals.
- **The real development database has NOT been migrated** (the application was never started against it). The next start will add the columns and table. To apply by hand instead:
  `ALTER TABLE orders ADD COLUMN IF NOT EXISTS discount_code VARCHAR(32); ALTER TABLE orders ADD COLUMN IF NOT EXISTS discount_amount NUMERIC(12,2);` and let the application create `coupons` (or ask me for its CREATE statement).
- **Adding a coupon** (template; the values are yours to choose, none were created): `INSERT INTO coupons (code, discount_type, value) VALUES ('<CODE-IN-UPPERCASE>', 'percent' or 'fixed', <number>);` Switch one off with `UPDATE coupons SET is_active = false WHERE code = '<CODE>';`

## Behaviour
- **Calculation:** one shared function (`services/coupons.py` `quote`) is used by the preview endpoint and by order creation, so the preview cannot disagree with the order.
- **Preview:** `POST /api/coupons/preview {code, items:[{product_id, quantity}]}`. The cart is priced from the database (prices or amounts sent by the browser are not read). Returns subtotal, discount and total. Failed guesses are limited to 10 per client per 15 minutes (then HTTP 429); successful checks never count; a shared limit also covers wrong codes sent when placing an order. Ordinary orders without a code never touch the limiter.
- **Order creation:** accepts only `discount_code`; discount and total fields in the request are ignored. The code is re-validated against the database inside the same transaction (a code switched off or removed between "Apply" and "Place order" returns "Invalid coupon code" and **no order is created and no stock is taken**; stock is now decremented only after the coupon check). The order stores code, discount amount and the discounted total.
- **Checkout:** a coupon field with Apply in the cart step; on success an applied line, Subtotal / Discount (CODE) / Total in the summary, the review step and the place-order button; Remove returns the original total; the field is hidden while a coupon is applied (one only); changing quantities asks the server again; an outage is reported as "Could not check the code right now", never as "invalid". The confirmation screen shows subtotal, discount and total. Amounts with paisa are shown with paisa ("Rs. 262.50").
- **COD:** unchanged rules; the stored (discounted) amount is what is due on delivery; the order stays unpaid until delivered.
- **Safepay:** **no payment code was changed.** It already creates the payment from, and verifies the paid amount against, `order.total_amount`. Proven on real PostgreSQL: a discounted order's tracker amount equals the discounted total; paying that amount settles the order; paying the undiscounted price does **not** settle it; cancelling a paid discounted order flags `refund_required` and the refund due is the discounted amount.
- **Receipt (UC-14):** original subtotal, "Discount (CODE)", final total, from stored values; a refund-pending receipt shows the amount to be refunded; old orders (no coupon) look as before; anything the stored lines cannot explain still shows as "Other adjustments".
- **E-mails:** the order confirmation shows Subtotal, Discount (CODE) and Total when a coupon was used; the two refund e-mails state the amount actually paid. Amounts now keep paisa (previously rounded to whole rupees; whole-rupee amounts print exactly as before).
- **Tracking / admin:** tracking shows the stored total; admin revenue (`sum(total_amount)`, excluding cancelled/expired) counts discounted totals (tested); the admin order rows carry the coupon code and discount.

## Files
**Created:** `backend/app/services/coupons.py`, `backend/app/security/coupon_access.py`, `backend/app/api/coupons.py`, `backend/tests/test_coupons.py`, `frontend/assets/js/utils/couponLogic.js`, `frontend/tests/couponLogic.test.mjs`.
**Modified:** `backend/app/db/models.py` (Coupon, Order columns), `backend/app/db/seed.py` (columns), `backend/app/main.py` (router), `backend/app/api/orders.py` (create_order, OrderOut), `backend/app/api/admin.py` (row fields), `backend/app/services/receipt.py`, `backend/app/services/mailer.py`, `backend/tests/test_postgres_integration.py` (13 tests appended, coupons table in the isolated schema), `frontend/config.js`, `frontend/assets/js/api/ordersApi.js`, `frontend/assets/js/pages/checkoutPage.js`, `frontend/assets/js/utils/receiptView.js`, `frontend/assets/css/checkout.css`, `frontend/assets/css/receipt.css`, `frontend/pages/checkout.html`, `payment-result.html`, `track-order.html` and `receipt.html` (cache-busting version numbers only).
Not touched: Safepay modules, webhook, expiry and refund workflows, UC-01/06/08.

## Test results (all actually run)
- **Backend, full suite with PostgreSQL: 792 passed, 0 failed, 0 skipped** (696 before + 96 new). Without PostgreSQL (`ROOMFIT_SKIP_PG_TESTS=1`): 736 passed, 56 skipped (the PostgreSQL tests).
  - *Fake-database tests, 84 new (`test_coupons.py`):* codes (valid, case, trimming, 18 malformed forms); percent, fixed, half-up rounding, caps, Rs. 1 floor and sub-rupee subtotals; preview (every failure gives the same message, DB pricing ignores client prices and totals, merged lines, bad carts, rate limit and that successes do not count); order creation (no coupon unchanged, empty code, stored values, COD, Safepay, tampered amounts ignored, revalidation, bad codes create nothing and take no stock, one coupon only, floor, shared limit); receipts (discount, no-coupon, old objects, refund due), e-mail text and paisa, no wording claims a refund.
  - *Real PostgreSQL (isolated schema), 13 new:* the table's CHECK/UNIQUE rules, stored values, null for no coupon, a rejected code leaves 0 orders and untouched stock (real rollback), revalidation on changed data, Rs. 1 floor, Safepay amounts/verification/refund flag, admin revenue, pre-coupon orders, the column migration on a legacy table.
- **Frontend `node --test`: 127 passed, 0 failed, 0 skipped** (117 before + 10 new): code format, only ids/quantities sent, paisa formatting, error messages (never "invalid" for outages), preview answer validation, receipt discount/refund rows, escaping.
- **Browser (Edge, real backend on an isolated PostgreSQL schema; Safepay keys blanked so Safepay could not be contacted, SMTP empty, so no real payment or e-mail):** 29 checks passed, 1 reported FAIL which is a flaw in my check, not the app (it compared lower-case text with the page's upper-case CSS display; the confirmation screen's content was correct: Subtotal Rs. 40,000, Discount (SAVE10) −Rs. 4,000, Total Rs. 36,000). Covered: percent and fixed coupons, case-insensitive entry, Remove, one coupon only, unknown/malformed/switched-off codes with the identical message (malformed sends no request), quantity change re-pricing, review step and button amounts, the browser sent only the code, stored values in the database, stock, receipt, tracking, tampered requests, a code that does not work creates no order, 100% coupon leaves Rs. 1, 12.5% rounding with paisa shown on the page, 375 px layout, and the guessing limit. No page errors.

## Real development database
The application and tests were **never connected to it for writing**; the only access was read-only queries (before/after). After this work: 20 orders (10 cancelled, 4 confirmed, 2 delivered, 2 expired, 2 pending: identical to after the earlier correction), 293 products, stock total 2919, no `coupons` table and no `discount_*` columns yet, no leftover test schemas. Nothing was staged or committed.

## Limitations and risks
- The real database still needs the (automatic or manual) migration and at least one coupon row before the feature can be used there.
- Coupons are managed by SQL only (as approved); a typo in a row is caught by the table's CHECK rules, but business mistakes (e.g. a 90% code) are not.
- With whole-rupee prices a percentage can create paisa; the customer sees and pays them (Safepay accepts two decimals).
- The guessing limiter is in memory and per process (resets on restart; not shared across several server processes), like the other limiters.
- A Safepay payment of a discounted order was not exercised against the real Safepay sandbox.
- The SRS/thesis/SDD/diagrams have not been updated (as instructed); they still describe UC-12 loosely.

# RoomFit Use-Case Implementation Audit

## Scope and method

This is a static comparison of the documented RoomFit use cases and functional requirements against the current frontend, FastAPI routes, services, and database models. The primary requirements sources are `../docs/SRS 1.2.docx`, `../docs/project report/Project Report.docx`, and `../docs/Thesis_v1.1_completed_chapters.docx`; the implementation is under `../fyp-for-me/`.

No application, database, external payment/mail service, or test suite was run for this audit. Existing test files are cited only as corroborating evidence, not as tests executed here. Historical results in `../fyp-for-me/docs/FINAL_STABILIZATION_PROGRESS.md` were not rerun or independently verified.

### Status definitions

- **Implemented** — the primary user-visible behavior described by the use case is present in the current application.
- **Partially implemented** — a related flow exists, but an identified documented capability is optional, constrained, or materially different.
- **Not implemented** — no current user-facing flow or backend capability was found for the described feature.

## Executive summary

| Status | Use cases |
|---|---:|
| Implemented | 10 |
| Partially implemented | 3 |
| Not implemented | 2 |
| **Total audited** | **15** |

The clearest gaps are **UC-08 Manage Favorites** and **UC-12 Apply Discount**: neither a user-facing feature nor corresponding persisted model/API was found. Other material variances are the optional AI analysis/recommendation dependencies (UC-05), legacy payment-provider requirements versus COD/Safepay in checkout (UC-13), and email confirmation instead of a distinct receipt artifact (UC-14).

## Use-case findings

| ID / documented use case | Status | Evidence and implementation assessment |
|---|---|---|
| **UC-01 View Product Details** | **Implemented** | The product API exposes visible catalogue entries and a by-ID lookup; the product detail page fetches the selected product and initializes its review summary. See [`products.py`](../fyp-for-me/backend/app/api/products.py#L142), [`productDetailPage.js`](../fyp-for-me/frontend/assets/js/pages/productDetailPage.js#L40), and [`productDetailPage.js`](../fyp-for-me/frontend/assets/js/pages/productDetailPage.js#L228). |
| **UC-02 Search Product** | **Implemented** | The catalogue page filters as the shopper types. Its search matches name, category, subcategory, style, material, and color; backend `q` search supports name/category/subcategory. See [`products.html`](../fyp-for-me/frontend/pages/products.html#L247), [`products.html`](../fyp-for-me/frontend/pages/products.html#L270), and [`products.py`](../fyp-for-me/backend/app/api/products.py#L142). |
| **UC-03 Filter Products** | **Implemented** | The catalogue applies category, maximum price, color, style, and material filters and supports sorting. Style/material controls are only populated for attributes recorded in the catalogue, so their available choices depend on data completeness. See [`products.html`](../fyp-for-me/frontend/pages/products.html#L270) and [`products.html`](../fyp-for-me/frontend/pages/products.html#L439). |
| **UC-04 Upload Room Image** | **Implemented** | The scanner accepts a room image and posts it to the upload API; the endpoint processes it through the injected image processor and returns scan/analysis data, with a separate progress endpoint. The browser and server validate uploads. See [`scannerPage.js`](../fyp-for-me/frontend/assets/js/pages/scannerPage.js#L39), [`upload.py`](../fyp-for-me/backend/app/api/upload.py#L253), [`upload.py`](../fyp-for-me/backend/app/api/upload.py#L305), and [`test_30_percent.py`](../fyp-for-me/backend/tests/test_30_percent.py#L48). |
| **UC-05 Get AI Recommendations** | **Partially implemented** | A recommendation service ranks catalogue items and applies category, subcategory, price, color, and room-size constraints. However, the scene-analysis providers are optional, and the application also treats recommendation-service initialization as optional; those failures can reduce or remove analysis/recommendation output rather than guarantee the complete documented hybrid-AI flow. See [`main.py`](../fyp-for-me/backend/app/main.py#L89), [`main.py`](../fyp-for-me/backend/app/main.py#L133), [`image_processor.py`](../fyp-for-me/backend/app/services/image_processor.py#L237), [`image_processor.py`](../fyp-for-me/backend/app/services/image_processor.py#L457), and [`recommendation_service.py`](../fyp-for-me/backend/app/services/recommendation_service.py#L283). |
| **UC-06 Add to Cart** | **Implemented** | Product cards and product details add products to the browser-persisted cart; out-of-stock products are disabled in the product card. See [`productCard.js`](../fyp-for-me/frontend/assets/js/components/productCard.js#L65), [`productDetailPage.js`](../fyp-for-me/frontend/assets/js/pages/productDetailPage.js#L335), and [`cart.js`](../fyp-for-me/frontend/assets/js/components/cart.js#L34). |
| **UC-07 Remove from Cart** | **Implemented** | The navbar cart renders a remove control and calls the cart removal method; identifiers are normalized before comparison. See [`navbar.js`](../fyp-for-me/frontend/assets/js/components/navbar.js#L293), [`navbar.js`](../fyp-for-me/frontend/assets/js/components/navbar.js#L322), [`navbar.js`](../fyp-for-me/frontend/assets/js/components/navbar.js#L345), and [`cart.js`](../fyp-for-me/frontend/assets/js/components/cart.js#L49). |
| **UC-08 Manage Favorites** | **Not implemented** | No favorites/wishlist API, database model, or user-facing favorites flow was found. The current model defines products, reviews, feedback, room layouts, and orders, but no favorites entity. See [`models.py`](../fyp-for-me/backend/app/db/models.py#L16), [`models.py`](../fyp-for-me/backend/app/db/models.py#L91), [`models.py`](../fyp-for-me/backend/app/db/models.py#L114), and [`models.py`](../fyp-for-me/backend/app/db/models.py#L159). |
| **UC-09 Track Order** | **Implemented** | A shopper can retrieve orders by the phone number provided at checkout; results show order status, payment state, items, total, and a Safepay pay-again link when relevant. Order lifecycle states are updated through the admin flow. This is application-level status tracking, not carrier/live shipment tracking. See [`track-order.html`](../fyp-for-me/frontend/pages/track-order.html#L49), [`track-order.html`](../fyp-for-me/frontend/pages/track-order.html#L83), [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L247), and [`admin.py`](../fyp-for-me/backend/app/api/admin.py#L51). |
| **UC-10 Checkout** | **Implemented** | Checkout is a guest, multi-step flow collecting delivery details and payment choice, then submitting order items to the backend. The backend validates required fields and rejects an empty order. See [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js#L36), [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js#L216), [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js#L413), and [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L148). |
| **UC-11 Place Order** | **Implemented** | The server resolves current product rows/prices, checks stock, decrements stock within the order transaction, persists the order, then attempts a confirmation email. See [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L178), [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L206), [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L223), and [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L240). |
| **UC-12 Apply Discount** | **Not implemented** | No coupon/discount input, validation endpoint, discount model, or order-total adjustment was found. The order total is calculated from server-side product prices and quantities. See [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L213). |
| **UC-13 Make Payment** | **Partially implemented** | Checkout currently offers Cash on Delivery and Safepay, with hosted checkout and server-side payment verification. The SRS describes EasyPaisa, so the documented provider-specific flow is not implemented as written. NayaPay references remain in legacy/admin code, but new orders accept only `cod` and `safepay`. See [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js#L226), [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L29), [`payments.py`](../fyp-for-me/backend/app/api/payments.py#L101), [`payments.py`](../fyp-for-me/backend/app/api/payments.py#L167), and [`test_safepay.py`](../fyp-for-me/backend/tests/test_safepay.py#L350). |
| **UC-14 Generate Receipt** | **Partially implemented** | The order confirmation email includes order number, items, total, payment method, and delivery address, but it is best-effort and can be unconfigured or fail. No separate receipt model, receipt-generation endpoint, or downloadable receipt was found. See [`mailer.py`](../fyp-for-me/backend/app/services/mailer.py#L44), [`mailer.py`](../fyp-for-me/backend/app/services/mailer.py#L127), [`orders.py`](../fyp-for-me/backend/app/api/orders.py#L240), and [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js#L508). |
| **UC-15 Provide Feedback** | **Implemented** | The application supports anonymous product ratings/comments and recommendation-specific good/bad votes. Recommendation votes are stored per scan/product and can be changed or withdrawn. The implementation is product/recommendation feedback rather than a general contact/support feedback channel. See [`reviews.js`](../fyp-for-me/frontend/assets/js/components/reviews.js#L106), [`reviews.py`](../fyp-for-me/backend/app/api/reviews.py#L116), [`feedbackBar.js`](../fyp-for-me/frontend/assets/js/components/feedbackBar.js#L25), and [`feedback.py`](../fyp-for-me/backend/app/api/feedback.py#L43). |

## Functional-requirement cross-check

The SRS identifies twelve functional requirements. Their implementation status follows the use-case evidence above:

| Requirement | Status | Basis |
|---|---|---|
| FR-01 Product Catalog Management | Implemented | Catalogue and product detail endpoints; admin catalogue management is also present. |
| FR-02 Room Image Upload | Implemented | UC-04. |
| FR-03 Hybrid Room Analysis and Furniture Recommendation | Partially implemented | UC-05; optional AI providers/services limit guaranteed end-to-end output. |
| FR-04 Product Search | Implemented | UC-02. |
| FR-05 Product Filtering | Implemented | UC-03; attribute availability is data-dependent. |
| FR-06 Shopping Cart Management | Implemented | UC-06 and UC-07. |
| FR-07 Favourites Management | Not implemented | UC-08. |
| FR-08 Order Tracking | Implemented | UC-09; current tracking is by phone and application status, not carrier tracking. |
| FR-09 Checkout | Implemented | UC-10; guest checkout. |
| FR-10 Order Placement | Implemented | UC-11; server-priced order and stock handling. |
| FR-11 Payment Processing | Partially implemented | UC-13; Safepay/COD replace the SRS's EasyPaisa flow. |
| FR-12 Receipt Generation | Partially implemented | UC-14; email confirmation exists, no distinct receipt artifact. |

## Documentation inconsistencies and limitations

1. **Use-case table captions are misaligned in the SRS.** The extracted table content and the nearby captions do not consistently identify the same UC; for example, the caption names “Upload Room Image” before content identified as UC-02 Search Product, and the next caption introduces “Get AI Recommendations” before UC-03 Filter Products. Treat the UC headings/content, not the table caption alone, as the requirement identifier.
2. **Payment provider names differ across versions.** The SRS names EasyPaisa, while current checkout permits COD and Safepay. Some legacy NayaPay support remains in backend/admin/mail code, but it is excluded from accepted new-order methods.
3. **Project report status tables conflict.** The report's newer implementation summary describes current search, payment, and guest-checkout behavior, while an older status table still includes stale/planned claims (including the old catalogue count and search status). The older table should not be read as a current implementation snapshot.
4. **The use-case diagram is legacy/stale.** It uses a generic `Actor1` and depicts features such as favorites, discounts, receipt generation, and legacy payment that do not all match the current runtime behavior. Update the diagram and requirements tables together when the requirements are revised.
5. **Historical test results are not current audit verification.** The stabilization progress file records prior test counts and explicitly does not establish that real orders/payments were exercised; no tests or external integrations were run as part of this audit.

## Evidence index

### Requirements and project documentation

- [`SRS 1.2.docx`](../docs/SRS%201.2.docx) — primary use-case and FR descriptions; includes caption/content mismatches and EasyPaisa-era payment requirements.
- [`Project Report.docx`](../docs/project%20report/Project%20Report.docx) — current and older implementation-status summaries; use-case coverage and status-version inconsistencies.
- [`Thesis_v1.1_completed_chapters.docx`](../docs/Thesis_v1.1_completed_chapters.docx) and [`Thesis_v.1.0.docx`](../docs/Thesis_v.1.0.docx) — comparison versions for use-case history.
- [`use-case-diagram.png`](../diagrams/thesis%20diagram%20img/use-case-diagram.png) — diagram assessed against the named UC list and runtime features.
- [`FINAL_STABILIZATION_PROGRESS.md`](../fyp-for-me/docs/FINAL_STABILIZATION_PROGRESS.md) — historical test counts/limits; not rerun for this audit.

### Implementation and test references

- Product browsing/search/filter: [`products.py`](../fyp-for-me/backend/app/api/products.py), [`products.html`](../fyp-for-me/frontend/pages/products.html), [`productDetailPage.js`](../fyp-for-me/frontend/assets/js/pages/productDetailPage.js).
- Upload/recommendations: [`upload.py`](../fyp-for-me/backend/app/api/upload.py), [`image_processor.py`](../fyp-for-me/backend/app/services/image_processor.py), [`scene_pipeline.py`](../fyp-for-me/backend/app/services/scene_pipeline.py), [`recommendation_service.py`](../fyp-for-me/backend/app/services/recommendation_service.py), [`test_room_size_filter.py`](../fyp-for-me/backend/tests/test_room_size_filter.py).
- Cart: [`cart.js`](../fyp-for-me/frontend/assets/js/components/cart.js), [`navbar.js`](../fyp-for-me/frontend/assets/js/components/navbar.js), [`productCard.js`](../fyp-for-me/frontend/assets/js/components/productCard.js).
- Orders/tracking/payments: [`orders.py`](../fyp-for-me/backend/app/api/orders.py), [`admin.py`](../fyp-for-me/backend/app/api/admin.py), [`payments.py`](../fyp-for-me/backend/app/api/payments.py), [`track-order.html`](../fyp-for-me/frontend/pages/track-order.html), [`checkoutPage.js`](../fyp-for-me/frontend/assets/js/pages/checkoutPage.js), [`test_safepay.py`](../fyp-for-me/backend/tests/test_safepay.py).
- Reviews/feedback/confirmation: [`reviews.py`](../fyp-for-me/backend/app/api/reviews.py), [`feedback.py`](../fyp-for-me/backend/app/api/feedback.py), [`models.py`](../fyp-for-me/backend/app/db/models.py), [`mailer.py`](../fyp-for-me/backend/app/services/mailer.py).

## Audit conclusion

The current application covers core product discovery, image upload, cart, checkout/order placement, phone-based status lookup, payment through COD/Safepay, and product/recommendation feedback. Favorites and discounts remain absent. AI recommendation completeness, SRS-specified EasyPaisa, and a distinct receipt artifact remain the main partial-coverage items. Existing source/worktree changes were not altered, and no tests or external services were run.

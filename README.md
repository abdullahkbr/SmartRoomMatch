<div align="center">

<img src="docs/readme/banner.jpg" alt="RoomFit: room-first furniture shopping" width="100%">

# RoomFit

### Find furniture that fits your space.

Upload a photo of your room, let the system find the floor and the empty space, then shop furniture
that really fits and see it placed in a 3D copy of your room.

### 🌐 Live demo: [smartroommatch.netlify.app](https://smartroommatch.netlify.app/)

[![Website on Netlify](https://img.shields.io/badge/Website-Netlify-00C7B7?logo=netlify&logoColor=white)](https://smartroommatch.netlify.app/)
[![API on Hugging Face](https://img.shields.io/badge/API-Hugging%20Face%20Space-FFD21E?logo=huggingface&logoColor=black)](https://abd1231231-roomfit-backend.hf.space/docs)
![Database on Neon](https://img.shields.io/badge/Database-Neon%20Postgres-00E599?logo=postgresql&logoColor=black)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-database-4169E1?logo=postgresql&logoColor=white)
![Three.js](https://img.shields.io/badge/Three.js-3D%20room-000000?logo=threedotjs&logoColor=white)
![Expo](https://img.shields.io/badge/Expo%20SDK%2058-React%20Native-000020?logo=expo&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-mobile-3178C6?logo=typescript&logoColor=white)

**Final Year Project · COMSATS University Islamabad, Abbottabad Campus**
*Official title: Augmented Reality Integrated E-Commerce Platform for Furniture*

[Live demo](#-live-demo-and-deployment) ·
[What it does](#-what-it-does) ·
[Screenshots](#-screenshots) ·
[How it works](#-how-it-works) ·
[Architecture](#-architecture) ·
[Run it](#-run-it-locally) ·
[Status](#-project-status-and-known-limits)

</div>

---

## ✨ What it does

Most furniture sites show a sofa and leave you to guess whether it fits. RoomFit starts from **your room**.

1. You upload one photo of your room and tell us its size.
2. The system checks the photo, finds the floor, the walls, doors, windows and the furniture already there.
3. It works out the **empty zones** on the floor and ranks the catalogue by what fits each zone, your budget and your colour.
4. It builds a **3D model of your room at real size** and places furniture in it. You can move, rotate, replace and remove pieces, and every move is checked against walls, door swings, windows and other furniture.
5. You save the design, add the pieces to your cart and check out.

RoomFit comes as a **website** and a **mobile app** (Expo, Android), both using the same FastAPI backend.

---

## 📸 Screenshots

<p align="center">
  <img src="docs/readme/home.jpg" alt="RoomFit home page" width="85%"><br>
  <sub><b>Home</b> · shop by room, featured pieces with a 3D badge, and a direct route into the room scanner</sub>
</p>

<p align="center">
  <img src="docs/readme/catalogue.jpg" alt="Furniture catalogue" width="85%"><br>
  <sub><b>Catalogue</b> · browse and filter the whole range</sub>
</p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/readme/scanner.jpg" alt="Room scanner"><br>
      <sub><b>Room scanner</b> · photo, room type, budget, colour and room size</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/readme/analysis.png" alt="Analysis progress"><br>
      <sub><b>Live analysis</b> · six steps with real progress while the server works</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/readme/room-3d.png" alt="3D room view"><br>
      <sub><b>3D room</b> · the photo turned into a real-size room with detected zones</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/readme/floor-plan.png" alt="Top view floor plan"><br>
      <sub><b>Top view</b> · true-scale floor plan with a one-foot grid</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/readme/empty-spaces.png" alt="Empty spaces and furniture that fits"><br>
      <sub><b>Empty spaces</b> · what fits each zone, with the space left over</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/readme/product.jpg" alt="Product details"><br>
      <sub><b>Product page</b> · size, colours, specifications and reviews</sub>
    </td>
  </tr>
</table>

> Screenshots were taken from the website during development. The mobile app has not been captured yet
> (see [Project status](#-project-status-and-known-limits)).

---

## 🧩 Features

| Area | What you get |
|---|---|
| **Room scanner** | JPG/PNG upload with validation, live progress, optional room size, colour and budget preferences |
| **Photo analysis** | ArUco marker scale, YOLOv8 object detection, SegFormer scene parsing (floor, walls, doors, windows), camera pose and floor measurement |
| **Recommendations** | CLIP-based ranking, filtered by room type, budget, colour and a real fit check against each empty zone |
| **3D room** | Textured room built at real size, drag/rotate/replace/remove furniture, collision checks against walls, door swings, windows and other pieces, auto-arrange |
| **Shopping** | Catalogue, product pages with 3D badge, cart, discounts and coupons, reviews |
| **Checkout** | Cash on Delivery and Safepay, order tracking by phone number, printable receipts |
| **Accounts** | Sign up and sign in, phone verification with a one-time code, favourites, saved designs, account settings |
| **Admin** | Orders, products, discounts, analytics and payment status |
| **Safety** | Rate limiting, escaped e-mail templates, expiry of unpaid orders with stock restored |
| **Mobile app** | Shop, cart, COD and Safepay checkout, sign in, order history and tracking, favourites, scanner (camera and gallery), 3D room viewer, saved designs, account settings |

---

## 🔄 How it works

### From a photo to a furnished room

```mermaid
flowchart TD
    A["Shopper picks room type, budget,<br/>room size and a photo"] --> B["Upload with progress"]
    B --> C{"Valid photo?"}
    C -- "no" --> X["Clear error, try again"]
    C -- "yes" --> D["Save original, decode, resize"]
    D --> E["Detect ArUco markers and<br/>existing furniture (YOLOv8)"]
    E --> F["Scene parsing: floor, walls,<br/>windows, doors (SegFormer)"]
    F --> G["Floor measurement, free space,<br/>camera pose"]
    G --> H["Rank catalogue with CLIP, filter by room,<br/>budget, colour and fit"]
    H --> I["Result: empty zones, recommendations"]
    I --> J["Build the 3D room at real size"]
    J --> K["Auto-arrange one group of fitting<br/>furniture per empty zone"]
    K --> L["Shopper edits: move, rotate,<br/>replace, remove (collision-checked)"]
    L --> M["Save design, add to cart, check out"]
```

### Placement rules in the 3D editor

Every move and rotation is tested before it is accepted. A piece is kept inside the room, away from walls and
other furniture, clear of door swings and window strips, and, when your photo showed furniture already there,
with walking space left around it. If a spot is not allowed, the piece is moved to the nearest free spot or the
move is refused.

### Order and payment flow

```mermaid
flowchart LR
    C["Cart"] --> Q["Order quote<br/>(price and discount)"]
    Q --> P{"Payment method"}
    P -- "Cash on Delivery" --> O1["Order placed,<br/>pay on delivery"]
    P -- "Safepay" --> O2["Order placed,<br/>waiting for payment"]
    O2 --> S{"Paid within 30 min?"}
    S -- "yes" --> PAID["Marked paid"]
    S -- "no" --> EXP["Expired, stock restored"]
    O1 --> T["Track order by number and phone, receipt"]
    PAID --> T
```

---

## 🏗 Architecture

```mermaid
flowchart TB
    subgraph Clients
        W["Website<br/>HTML, CSS, JavaScript, Three.js"]
        M["Mobile app<br/>Expo, React Native, TypeScript"]
    end

    subgraph Backend["FastAPI backend"]
        API["REST API<br/>products, upload, room3d, layout,<br/>orders, payments, account, admin"]
        subgraph Vision["Room analysis"]
            V1["Image validator"]
            V2["ArUco markers"]
            V3["YOLOv8-seg"]
            V4["SegFormer scene parser"]
            V5["Floor metrology and free space"]
        end
        subgraph Recs["Recommendation and 3D"]
            R1["CLIP ranking and fit checks"]
            R2["3D room builder"]
            R3["Layout auto-arrange"]
        end
        BG["Background job<br/>expires unpaid orders every 60 s"]
        MAIL["E-mail and SMS one-time codes"]
    end

    DB[("PostgreSQL")]
    FS[("File storage<br/>uploads and processed images")]
    SP["Safepay<br/>(payment provider)"]
    AI["Optional cloud AI<br/>Gemini, Groq, Hugging Face"]

    W --> API
    M --> API
    API --> Vision
    API --> Recs
    API --> DB
    API --> FS
    API --> MAIL
    API --> SP
    Vision -.-> AI
    BG --> DB
```

### Tech stack

| Layer | Technology |
|---|---|
| Website | HTML, CSS, vanilla JavaScript (ES modules), Three.js for the 3D room |
| Mobile app | Expo SDK 58, React Native 0.88, React 19, TypeScript, React Navigation, `expo-gl` + Three.js, `expo-camera`, `expo-image-picker`, SecureStore |
| Backend | Python 3.12, FastAPI, Uvicorn, SQLAlchemy, Pydantic |
| Database | PostgreSQL |
| Vision and AI | OpenCV, ArUco, Ultralytics YOLOv8-seg, SegFormer (ADE20K), OpenCLIP, optional Gemini, Groq and Hugging Face |
| Payments | Cash on Delivery, Safepay |
| Hosting (demo) | Netlify (website), Hugging Face Space (backend), Neon (PostgreSQL) |
| Tests | pytest (backend), Node test runner (website), Vitest (mobile) |

---

## 📁 Project structure

```
smartroomfit/
├── backend/        FastAPI server
│   ├── app/
│   │   ├── api/        routes: products, upload, room3d, layout, orders, payments, account, admin ...
│   │   ├── services/   mailer, SMS, order expiry, recommendations, 3D room, layout
│   │   ├── cv/         camera pose, depth, free space, metrology, scene parsing, zones
│   │   ├── security/   customer auth, passwords, admin auth, rate limiting
│   │   └── db/         models, session, seed
│   ├── tests/          pytest suite
│   └── start.bat       Windows launcher
├── frontend/       website (static files, no build step)
│   ├── pages/          shop, product, scanner, room view, checkout, account, admin ...
│   ├── assets/js/      pages, components, API clients, geometry and pricing logic
│   └── tests/          Node test suite
├── mobile/         Expo / React Native app
│   └── src/            api, auth, cart, checkout, payments, orders, favorites,
│                       scanner, room (3D), designs, screens, components
├── documents/      thesis, diagrams, presentations, design notes
└── docs/readme/    images used by this README
```

---

## 🌐 Live demo and deployment

The demo runs on three free services:

| Part | Where | Address |
|---|---|---|
| Website | Netlify | <https://smartroommatch.netlify.app/> |
| Backend (FastAPI) | Hugging Face Space | <https://abd1231231-roomfit-backend.hf.space> (API documentation at `/docs`) |
| Database | Neon (PostgreSQL) | private connection string, held as a Space secret |

```mermaid
flowchart LR
    U["Browser"] --> N["Netlify<br/>static website"]
    N -- "fetch, HTTPS + CORS" --> H["Hugging Face Space<br/>FastAPI backend"]
    H --> D[("Neon<br/>PostgreSQL")]
    M["Mobile app<br/>(Expo)"] -. "same API" .-> H
```

**Try it:** open the website, browse the 293 products, add a piece to the cart and check out with **Cash on Delivery**,
or upload a room photo in the scanner. The demo database is seeded from `backend/storage/catalog_manifest.json`, every
product has a stock of 10, and orders you place are stored in that database.

**How it is wired**

- **Website:** `frontend/` is published as it is (Netlify: base directory `frontend`, no build command). The backend
  address is one line, `API_BASE` in `frontend/config.js`. A push to `main` redeploys the site.
- **Backend:** runs in a Space made with the Gradio SDK on the free **ZeroGPU** hardware, because free accounts cannot use
  Docker Spaces or cpu-basic. `space_app.py` starts the FastAPI app and mounts a small status page at `/ui`; the backend
  itself runs on CPU and never uses the GPU.
- **Configuration:** set as Space secrets and variables, never committed: `DATABASE_URL`, `ADMIN_PASSWORD`,
  `CORS_ORIGINS` (the Netlify address), `FRONTEND_URL`, `DEBUG`, `MAIL_ENABLED`.
- **Redeploy the backend:** run `deploy/huggingface/prepare_space.ps1`, then push the folder it creates to the Space.
  Full steps, including the Neon setup and the troubleshooting notes, are in
  [`deploy/huggingface/README.md`](deploy/huggingface/README.md).

**What to expect from a free demo**

- A Space that nobody has opened for a while sleeps. The first request can take a minute; later ones are fast.
- Room photos you upload are kept on the Space's disk, which is wiped when it restarts. Products, accounts and orders live
  in the database and stay.
- Safepay does not work (provider issue, see [Project status](#-project-status-and-known-limits)). Use Cash on Delivery.
- The 3D furniture models are not deployed, so the 3D room shows size boxes instead of the real models.

---

## 🚀 Run it locally

### Requirements

- Python 3.12, PostgreSQL, and a few GB of free disk and RAM (the backend loads vision models; the first start takes about 40 seconds)
- a recent Node.js for the website tests and the mobile app

### 1. Backend

```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `backend\.env` and set at least `DATABASE_URL`, `ADMIN_PASSWORD` and `CORS_ORIGINS`. API keys for Gemini, Groq and
Hugging Face are optional. Then start the server:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

or double-click `start.bat`. Check it at <http://127.0.0.1:8000/docs>.

> Starting the backend runs a sweep that expires overdue unpaid Safepay orders and restores their stock, so it writes
> to whichever database `DATABASE_URL` points at. Use a test database while developing.

### 2. Website

The website is static. In a second terminal:

```powershell
cd frontend
python -m http.server 5500
```

Open <http://localhost:5500>. The backend address is a single line in `frontend/config.js` (`API_BASE`). In the
repository it points at the **deployed backend** (the Hugging Face Space). To use your own backend, change it to
`http://127.0.0.1:8000` and add the website's address (`http://localhost:5500`) to `CORS_ORIGINS` in the backend `.env`.

### 3. Mobile app

```powershell
cd mobile
npm install
copy .env.example .env
npx expo start
```

In `mobile\.env` set `EXPO_PUBLIC_API_BASE_URL` to your computer's **Wi-Fi address**, for example
`http://192.168.1.10:8000`. `localhost` and `127.0.0.1` mean the phone itself, not your computer. The backend must then
listen on all interfaces:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

To use the deployed backend instead, set it to `https://abd1231231-roomfit-backend.hf.space`; no local backend is needed
then. Restart Expo after changing `.env`, because Expo reads `EXPO_PUBLIC_*` values at start-up.

---

## 🔌 API overview

Interactive documentation is served at `/docs`. The main groups are:

| Group | Examples |
|---|---|
| Catalogue | `GET /api/products`, `GET /api/products/categories`, `GET /api/products/colors` |
| Scanner | `POST /api/upload`, `GET /api/upload/progress/{id}` |
| 3D room | `GET /api/room3d/suggest/{upload_id}`, `POST /api/room3d` |
| Layout | `POST /api/layout/auto`, `POST` and `GET /api/layout/{upload_id}` |
| Orders | `POST /api/orders`, `GET /api/orders/track`, `GET /api/orders/{id}/receipt` |
| Payments | `POST /api/payment/safepay/{order_id}/start`, `GET /api/payment/safepay/{order_id}/status` |
| Account | `GET` and `PATCH /api/account/me`, `/api/account/favorites`, `/api/account/designs`, `/api/account/password` |
| Verification | phone one-time codes (`/api/verification/...`) |
| Admin | `/api/admin/...` for orders, products, discounts and analytics |

The room geometry, zone detection and layout editor are explained in
`documents/guidance_notes/understand the project/ROOM_3D_LAYOUT.md`.

---

## 🧪 Tests

```powershell
# Backend
cd backend
venv\Scripts\activate
pytest tests/ -v

# Website
cd frontend
node --test tests/*.test.mjs

# Mobile app
cd mobile
npm run typecheck
npm test
```

Last run of the automated checks that do not need a server or a phone:

| Suite | Result |
|---|---|
| Mobile unit tests (Vitest) | 475 passed, 0 failed (31 files) |
| Mobile type check (`tsc --noEmit`) | 0 errors |
| Mobile Expo Doctor | 20 of 20 checks passed |
| Mobile Android export | bundled successfully |
| Website tests (Node) | 233 passed, 0 failed |

Some backend tests need a PostgreSQL database; see `backend/tests/` for details.

---

## 📌 Project status and known limits

Being clear about what has and has not been proven:

- **Safepay is unresolved.** The Safepay sandbox returned HTTP 404 on its order-init call, so RoomFit answered 502 when
  starting a payment. This is a provider-side problem that has not been fixed. **Cash on Delivery is the payment
  method to demonstrate.**
- **The mobile app has not been tested on a phone.** It compiles, type-checks, exports for Android and passes its unit
  tests, but camera, gallery, 3D rendering and touch gestures have not been verified on a real device.
- **The demo hosting is free-tier.** The backend Space sleeps when idle and loses uploaded photos on restart, and the
  database is a free Neon project. Fine for a demonstration, not for real traffic.
- **3D furniture models are not in this repository.** See the next section. Where a model is missing, the 3D room shows
  a size box for that piece. The mobile app also shows size boxes for any model over 12 MB.
- **Room size from a single photo is an estimate.** Sizes of zones the photo does not show are marked as estimated in
  the interface.
- **Mobile editing limits.** Back-wall corners cannot be dragged and empty zones cannot be edited on the phone.

### 3D models (.glb) are not in this repository

The furniture 3D models (`.glb` files, about 7 GB in total, 445 files) are excluded by `.gitignore` because a
repository this large cannot be pushed to GitHub in one go. Everything else (backend, website, mobile app, thesis
documents) is included.

- **Where they live:** `frontend/assets/models/`, `frontend/assets/models-abo/` and the product folders under
  `frontend/assets/images/` (for example `images/v2/tables/`).
- **Where to get them:** the original project repository (`AIZAZULLAH10/fyp-for-me`, branch `feature/3d-room-layout`)
  still contains them. Clone it, or copy the same folders from the project backup, and keep the same folder names.
  A sparse checkout may leave `models/` and `images/v2/` out of a clone, so check with `git sparse-checkout list`.
- **Without them:** the website and the mobile app still run. Product photos that are plain images are included.
- **Adding models back:** put the `.glb` files into the folders above. Git ignores them, so they will not appear as
  changes.

---

## 📚 Documents

Thesis chapters, UML and data-flow diagrams, the database diagram and presentation slides are in
[`documents/`](documents/). Notes on how the room geometry and layout work are in
`documents/guidance_notes/`.

---

<div align="center">

**RoomFit** · Final Year Project · COMSATS University Islamabad, Abbottabad Campus
Supervisor: Ms. Hifza Ali

<sub>RoomFit was formerly called SmartRoomMatch.</sub>

</div>

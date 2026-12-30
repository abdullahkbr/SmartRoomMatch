# Deploy the RoomFit backend free: Hugging Face Space + Neon database

The backend runs in a **Hugging Face Space on the free CPU tier** and keeps its data in a **Neon** PostgreSQL database
(free, no card needed). The website stays on Netlify.

Docker Spaces are paid on some accounts, so the default here is a **Gradio SDK Space**: Hugging Face runs
`space_app.py`, which starts the FastAPI backend on port 7860. The Space does not use Gradio itself. (If your account
has Docker Spaces, run `prepare_space.ps1 -Mode docker` instead and choose the Docker SDK.)

> This has not been run on Hugging Face yet. The package list was checked with `pip install --dry-run` (no conflicts),
> but the first build on Hugging Face is the real test. If the build log shows an error, send the last lines of it.
> Choose hardware **CPU basic (free)** when creating the Space, not ZeroGPU.

## Limits of the free plan

- A Space that nobody opens for a couple of days goes to sleep. The first request after that takes a few minutes. Open
  it once before a demo.
- The Space disk is wiped on every restart: uploaded room photos and processed images are lost. Products, accounts and
  orders live in Neon and are kept.
- Safepay does not work (provider returned 404). Demonstrate Cash on Delivery.

## 1. Database on Neon

1. Sign up at <https://neon.tech> and create a project (any name, nearest region).
2. Copy the **connection string**. Make it use the SQLAlchemy driver and SSL:

   ```
   postgresql+psycopg2://USER:PASSWORD@HOST/DBNAME?sslmode=require
   ```

   (Neon shows `postgresql://...`; add `+psycopg2` after `postgresql` and keep `?sslmode=require`.)
3. Fill it with the products from your laptop. In a Command Prompt:

   ```
   cd /d "D:\Desktop\100%\smartroomfit\backend"
   set DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST/DBNAME?sslmode=require
   venv\Scripts\python.exe -m app.db.seed
   ```

   The `set` line is only for that window; it does not touch `backend\.env`. Seeding writes **only to Neon**. It loads
   the product list from `backend/storage/catalog_manifest.json`, so no customer data from your laptop is copied.

## 2. Build the Space folder

```
powershell -ExecutionPolicy Bypass -File "D:\Desktop\100%\smartroomfit\deploy\huggingface\prepare_space.ps1"
```

This creates `D:\Desktop\100%\roomfit-space` (about 56 MB). It contains `space_app.py`, `requirements.txt`,
`packages.txt`, the Space README, `backend/` (without `.env`, tests, uploads and backups) and the website's images and
thumbnails. It never includes `.env` or `.glb` models. The script is safe to run again; it clears the folder first.

## 3. Create the Space

1. Sign up at <https://huggingface.co>. Create a **New Space**: any name (for example `roomfit-backend`), SDK **Gradio** (template **Blank**),
   hardware **CPU basic (free)**, visibility **Public** or Private.
2. Create an access token with **write** permission (Settings, Access Tokens). Use it as the password when git asks.
3. Push the folder:

   ```
   cd /d "D:\Desktop\100%\roomfit-space"
   git init
   git add .
   git commit -m "RoomFit backend"
   git branch -M main
   git remote add space https://huggingface.co/spaces/YOUR_USER/roomfit-backend
   git push space main --force
   ```

   (`--force` is needed only because a new Space starts with a placeholder commit.)

## 4. Secrets and variables

In the Space: **Settings, Variables and secrets**.

| Name | Type | Value |
|---|---|---|
| `DATABASE_URL` | Secret | the Neon string from step 1 |
| `ADMIN_PASSWORD` | Secret | a strong password for the admin page |
| `CORS_ORIGINS` | Variable | `["https://smartroommatch.netlify.app"]` |
| `FRONTEND_URL` | Variable | `https://smartroommatch.netlify.app` |
| `DEBUG` | Variable | `false` |
| `MAIL_ENABLED` | Variable | `false` |

Do not add your Safepay keys. After saving, the Space rebuilds. Watch **Logs**; the build takes several minutes (it
downloads torch and the models) and the first start takes about a minute.

## 5. Check it

Your backend address is `https://YOUR_USER-roomfit-backend.hf.space`.

- `https://YOUR_USER-roomfit-backend.hf.space/docs` should show the API documentation.
- `https://YOUR_USER-roomfit-backend.hf.space/api/products` should return the product list.

## 6. Point the website at it

In `frontend/config.js` set:

```js
export const API_BASE = "https://YOUR_USER-roomfit-backend.hf.space";
```

Commit and push to `main`. Netlify redeploys by itself. Then open the Netlify site and try a product, the scanner and a
Cash on Delivery order.

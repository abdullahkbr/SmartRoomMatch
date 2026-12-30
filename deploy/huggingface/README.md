# Deploy the RoomFit backend free: Hugging Face Space + Neon database

The backend runs in a **Hugging Face Space** and keeps its data in a **Neon** PostgreSQL database (free, no card
needed). The website stays on Netlify.

A **free** Hugging Face account can only create Gradio Spaces on **ZeroGPU** hardware: Docker Spaces are marked paid and
switching to cpu-basic needs a PRO subscription. So the default here is a **Gradio SDK Space** on ZeroGPU. Hugging Face
runs `space_app.py`, which starts the FastAPI backend and mounts a small Gradio status page at `/ui`. ZeroGPU insists on
one `@spaces.GPU` function, so `space_app.py` has a no-op one; the backend itself runs on CPU and never uses the GPU.
(If your account has Docker Spaces, run `prepare_space.ps1 -Mode docker` instead and choose the Docker SDK.)

> **Status:** deployed and checked on 30 to 31 December 2026. The Space reaches *Running*, `/docs` and `/api/products`
> answer, 293 products come from Neon, CORS works for the Netlify site, and the shop pages load in a browser. The
> Dockerfile (Docker mode) has not been built.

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

4. **Give the products a stock.** The seed leaves every product at stock 0, which makes the shop show everything as
   unavailable and leaves the home page's featured row empty. In the same window:

   ```
   venv\Scripts\python.exe -m scripts.set_stock --missing 10 --yes
   ```

   (10 units each is only a demo value. `--show` prints the current stock; see `scripts/set_stock.py` for per-type and
   per-product options.)

## 2. Build the Space folder

```
powershell -ExecutionPolicy Bypass -File "D:\Desktop\100%\smartroomfit\deploy\huggingface\prepare_space.ps1"
```

This creates `D:\Desktop\100%\roomfit-space` (about 56 MB). It contains `space_app.py`, `requirements.txt`,
`packages.txt`, the Space README, `backend/` (without `.env`, tests, uploads and backups) and the website's images and
thumbnails. It never includes `.env` or `.glb` models. The script is safe to run again; it clears the folder first.

## 3. Create the Space

1. Sign up at <https://huggingface.co>. Create a **New Space**: any name (for example `roomfit-backend`), SDK **Gradio** (template **Blank**).
   Leave the hardware on **ZeroGPU** (the only free choice; cpu-basic needs PRO). Visibility **Public**, because the
   website calls the API from the browser and a private Space would refuse it.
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

## Troubleshooting and things to know

- **Space status** (no login needed for a public Space): `https://huggingface.co/api/spaces/YOUR_USER/roomfit-backend`
  shows the `stage` (`BUILDING`, `RUNNING`, `RUNTIME_ERROR`) and the last error.
- **A public Space shows its errors to everyone.** If a secret holds the wrong thing, the error message prints it. A
  `DATABASE_URL` that is not a valid URL made SQLAlchemy print the text it could not parse, so a password pasted into the
  wrong secret appeared in public. Paste each value into its own secret, and treat anything that appeared in an error as
  leaked and replace it.
- **Admin login says "Incorrect password."** The `ADMIN_PASSWORD` secret holds something else. Hugging Face never shows a
  secret's value again, so re-enter it (and keep a copy of it yourself).
- **Shop shows "Loading" or no products.** Open the browser console. A `Cannot reach the backend` or CORS message means
  `API_BASE` or `CORS_ORIGINS` is wrong; the Space sleeping gives a slow first answer. A page with no products and no
  error usually means every product has stock 0 (step 1.4).
- **`git push` of images or `.pt` files to the Space.** Hugging Face rejects binary files sent as plain git, so the folder
  contains a `.gitattributes` that sends them through Git LFS (install `git-lfs` first). Put the access token **in the
  push URL** (`https://USER:TOKEN@huggingface.co/spaces/USER/NAME`). Sending it as an `http.extraHeader` makes git-lfs
  forward it to Amazon S3, which answers *Client error*.
- **Port.** `space_app.py` prints which port it tries (`[space_app] port ...`) in the Space log and takes the first free one.
- **Access tokens.** Use a token only for the push, then delete it in Hugging Face, Settings, Access Tokens.

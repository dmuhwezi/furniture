# Modern Furniture

A small Django storefront for browsing furniture, managing a shopping cart, and submitting order requests.

## Run locally with SQLite

1. Create a virtual environment: `python -m venv .venv`
2. Activate it in PowerShell: `.\.venv\Scripts\Activate.ps1`
3. Install dependencies: `python -m pip install -r requirements.txt`
4. Create database tables: `python manage.py migrate`
5. Create an admin account: `python manage.py createsuperuser`
6. Start the server: `python manage.py runserver`
7. Add categories and products at `http://127.0.0.1:8000/admin/`.

The shop is at `http://127.0.0.1:8000/`. Product images can be added as image URLs in the admin.
The migrations also load a small demo catalog so the featured and offer sections have example products. Replace the sample descriptions, prices, images, and stock with your real inventory before accepting orders.

## Use PostgreSQL

The app uses PostgreSQL when `DATABASE_URL` is set and SQLite for local development otherwise. Neon CLI stores local pooled and direct database URLs in `.env.local`, which Django loads automatically. Set the database URL in PowerShell before running migrations:

```powershell
$env:DATABASE_URL = "postgresql://USER:PASSWORD@localhost:5432/modern_furniture"
python manage.py migrate
python manage.py runserver
```

Use your database provider's connection URL and keep it out of source control. `DATABASE_URL` supports the standard PostgreSQL URL format, including query parameters such as `sslmode=require`.

## Deploy to Vercel

The project includes a minimal [`vercel.json`](./vercel.json) with schema validation. Vercel detects `manage.py` and the Django WSGI/ASGI entry point automatically, runs `collectstatic`, and serves files from `STATIC_ROOT`; no custom routes or build command are needed.

1. Push this project to GitHub and import the repository into Vercel. Keep the project root set to the folder containing `manage.py` and `requirements.txt`.
2. The `modern-furniture-shop` Neon project (EU Central) is linked to this workspace in the git-ignored `.neon` file. Neon CLI stores its branch connection strings in the git-ignored `.env.local`; Django loads that file for local development. Set Neon's **pooled** connection string (hostname contains `-pooler`) as `DATABASE_URL` in the Vercel project's **Production** and **Preview** environment variables. Copy it from `.env.local` or the Neon dashboard; do not commit it. SQLite is only for local development; Vercel's function filesystem is not persistent.
3. Generate a strong Django secret with `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"` and set it as `DJANGO_SECRET_KEY`. Set `DJANGO_DEBUG=False`.
4. Optionally set `DJANGO_ALLOWED_HOSTS` to a comma-separated list of your custom domain(s). Vercel deployment hosts under `vercel.app` are already allowed. Add custom domain origins to `DJANGO_CSRF_TRUSTED_ORIGINS`, for example `https://shop.example.com`.
5. Before serving traffic, apply migrations to Neon using its **direct/unpooled** connection string (hostname has no `-pooler` suffix). In PowerShell, set `$env:DJANGO_DATABASE_URL = $env:DATABASE_URL_UNPOOLED`, run `python manage.py migrate`, then run `Remove-Item Env:DJANGO_DATABASE_URL`. Django uses this override for migrations while preserving the pooled `DATABASE_URL` for normal app traffic. Migrations are intentionally not run automatically during Vercel builds.
6. Deploy. Vercel automatically collects the Django static files during the build.

The cart uses Django's database-backed sessions, so configure the persistent database before deployment. Persistent S3-compatible media storage is required on Vercel for uploaded 3D models and reference images. Set `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, and `AWS_SECRET_ACCESS_KEY`; set `AWS_S3_REGION_NAME` for AWS or `AWS_S3_ENDPOINT_URL` and `AWS_S3_REGION_NAME` as required by your compatible provider. Optionally set `AWS_S3_CUSTOM_DOMAIN` for a media CDN and `AWS_QUERYSTRING_AUTH=False` only if the bucket/CDN is configured for public reads. The app uses `django-storages` for uploads and fails clearly at startup if the required Vercel media credentials are missing. Configure the bucket's CORS policy to allow model/image reads from your Vercel site.

To generate 3D models from reference photos, set `MESHY_API_KEY` in Vercel's Production and Preview environments. This key is used only server-side. The integration uses Meshy's [Multi-Image to 3D API](https://docs.meshy.ai/en/api/multi-image-to-3d), which requires API access and may consume paid credits.

Set environment variables separately for Preview and Production, and never commit database URLs, secret keys, or storage credentials to the repository. The Neon project is not automatically connected to a Vercel project: add the pooled Neon URL to Vercel yourself. Run `neon env pull` after switching Neon branches to refresh local connection variables.

## Store management

All storefront prices are displayed as whole Ugandan shillings (UGX); enter product prices in UGX in the admin. Demo prices were converted from their original sample-dollar amounts using an approximate rate of UGX 3,700 per USD. These are sample prices, not a live exchange-rate conversion or recommended retail prices. Use `/admin/` to add furniture and categories, upload product image links, update stock, and mark items as featured. Set an item's **Compare at price (UGX)** higher than its current price to show it in Special offers. Customer name, email, delivery address, order status, item prices, and quantities are saved with each order.

To generate a model from photos, open a product in `/admin/`, upload one to four JPG, PNG, or WebP reference images (up to 20 MB each) in **Product reference images**, and save. Put the front view first by giving it the lowest sort order. If no reference images are uploaded, the product's **Image URL** is used when available. Choose **Generate 3D model** to submit the images to Meshy; this can use paid credits. The admin page tracks generation and saves the resulting GLB to persistent media storage. Review the generated model before publishing because image-to-3D is an approximation, not an exact scan. Meshy generates one finish; alternate colors or materials require a model authored with named variants using the glTF `KHR_materials_variants` extension.

You can also upload a self-contained `.glb` model directly in the product's **3D model** field. Customers can drag to rotate, use the spin and zoom controls, and jump to front, side, back, and top views. To offer alternate colors or materials on an uploaded model, author named variants into the GLB; those finishes appear in the product page's **Finish** selector. Without a model, the product's regular image is shown.

## Current checkout behavior

Checkout records the customer's details, reserves inventory by decrementing stock, and creates an order visible in the admin. It does not collect payment or arrange shipping automatically; contact the customer to confirm both.

## Before deploying

- Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, and `DJANGO_ALLOWED_HOSTS`.
- Configure a production database and static-file hosting.
- Add and test a payment provider before accepting online payments.

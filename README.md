# the Slim FATTY (`theslimfatty.com`)

A lean, mobile-first recipe and food blog built with **Django**, **Tailwind CSS v4**, and **PostgreSQL**, deployed on **AWS Elastic Beanstalk**.

Designed as a fast, zero-bloat alternative to heavy CMS platforms—built with strict separation of concerns, server-rendered templates, **AWS S3** media storage, and a minimal frontend footprint. Fork it, configure your `.env` and S3 buckets, and make it yours.

🔗 **Live Site:** [https://theslimfatty.com](https://theslimfatty.com) 😊🍩

---

## Key Features

- **Mobile-First & Zero-Crop Gallery:** Responsive, mobile-first layout pairing portrait and landscape images by aspect ratio into balanced rows (cached via Django's cache layer) without cropping, paired with a full-screen lightbox (`#customLightbox`).
- **Live Search & Autocomplete:** Instant, `Case`/`When` priority-ranked Django ORM search across recipe titles, tags, categories, intros, and recipes.
- **Editorial Typography & Hanging Brand Lockup:** Custom Jupiter, Versailles, and Cardo typography with a donut lockup overhanging the sticky header via negative margin and vertical translation, plus hover-transitioned inline SVGs.
- **Cook Mode (Screen Wake Lock):** Native `navigator.wakeLock.request('screen')` toggle with visibility re-acquisition and graceful fallback when unsupported.
- **Custom Contact Page:** Contact flow with honeypot and signed timestamp checks, IP rate limiting in production, and **Cloudflare Turnstile** verification.
- **Dark & Light Mode + Automated Social:** Full Tailwind CSS v4 theming, **GA4** analytics, and a scheduled cron pipeline (`publish_next_instagram` with `google-genai` captions).

---

## Architecture & Security

- **Separation of Concerns:** Modular Django apps (`blog`, `contact`, `accounts`), isolated static/media pipelines via **AWS S3**, and server/proxy configuration via `.ebextensions` and `.platform`.
- **Environment Isolation:** Strict local vs. production parity—secrets, hostnames, and credentials are loaded from `.env` locally and Elastic Beanstalk environment variables in production, kept out of Git via `.gitignore` and excluded from EB bundles via `.ebignore`.
- **Automated Cloud Backups:** Includes `make_backup.sh` (excluded from EB bundles via `.ebignore`) to create compressed snapshots synced to `$HOME/Library/CloudStorage/Dropbox/the_slim_fatty_backups`.

---

## Tech Stack

- **Backend:** Python, Django, PostgreSQL (AWS RDS), Gunicorn (`Procfile`), `django-prose-editor`, `django-ses`, `google-genai`
- **Frontend:** Tailwind CSS v4, Alpine.js 3, Vanilla JavaScript, HTML5
- **Storage & Media:** AWS S3 (media & image buckets), local filesystem storage in local dev
- **Infrastructure & Deployment:** AWS Elastic Beanstalk (Amazon Linux 2023), Nginx (`.platform/nginx/conf.d/proxy.conf`), `.ebextensions` (`01-django.config`, `02-django.config`, `03-cron.config`, `alb-http-to-https-redirection-full.config`)
- **Security & Analytics:** Cloudflare Turnstile, Google Analytics 4

---

## Fork & Run Locally

1. **Fork and clone the repository:**
   ```bash
   git clone [https://github.com/slimsnerdy/the_slim_fatty.git](https://github.com/slimsnerdy/the_slim_fatty.git)
   cd the_slim_fatty
   ```

2. **Create a virtual environment with `uv` and install dependencies:**
   ```bash
   uv venv
   source .venv/bin/activate
   uv pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   Create a `.env` file in the project root with your required settings:
   - `SECRET_BOX` (Django secret key)
   - `BOSSY` (hidden admin URL path)
   - `JUPITER` (time zone, e.g., `America/Los_Angeles`)
   - `DEV`, `PROD`, `BABA`, `YAGA` (allowed host entries)
   - `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`

   When `USE_PROD` is unset locally, Django uses local filesystem storage and console email, and Turnstile falls back to Cloudflare's dummy test keys—so AWS S3 and Turnstile credentials are optional for local development.

4. **Run migrations & start the dev server:**
   ```bash
   python manage.py migrate
   python manage.py runserver
   ```

5. **Run the Tailwind CSS watcher (separate terminal):**
   Download the standalone Tailwind CSS v4 CLI binary into the project root as `./tailwindcss` (ignored via `.gitignore`), then run:
   ```bash
   ./tailwindcss -i ./static/css/src/input.css -o ./static/css/dist/output.css --watch
   ```

---

## Deployment

Deployments are automated via the Elastic Beanstalk CLI:
```bash
eb deploy
```
`.ebextensions` and `.platform` configure Django commands, cron jobs, HTTPS redirection, and Nginx proxying on Amazon Linux 2023.

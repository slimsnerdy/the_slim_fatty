# Production Sync Notes (`legacy-bootstrap` → `main`)

This document records all files added, modified, or intentionally excluded when porting the Instagram publishing automation, `/linkinbio/` landing page, and `0.2.0-beta` versioning from the `legacy-bootstrap` branch onto `main` (Tailwind CSS v4).

---

## 1. New Files Ported from `legacy-bootstrap`

| File | Purpose |
| :--- | :--- |
| `.ebextensions/03-cron.config` | Installs `/etc/cron.d/theslimfatty_instagram_cron` to run `scripts/run_publish_instagram.sh` on Tue, Thu, and Sun at 19:00 UTC (11:00 AM PST) and ensures executable permissions. |
| `scripts/run_publish_instagram.sh` | Executable (`chmod +x`) Elastic Beanstalk cron wrapper that loads EB environment variables via `/opt/elasticbeanstalk/bin/get-config environment`, activates `/var/app/venv/*/bin/activate`, and runs `python manage.py publish_next_instagram >> /var/log/instagram_publish.log 2>&1`. |
| `blog/services/__init__.py` | Package marker for `blog/services/`. |
| `blog/services/caption.py` | `generate_caption(title, description, ingredients)` using `google-genai` (`gemini-2.5-flash` via `GEMINI_API_KEY`) with 3-attempt retry/backoff and a metadata fallback caption. |
| `blog/services/instagram.py` | Meta Graph API (`v26.0`) helpers `publish_photo_to_instagram` and `publish_carousel_to_instagram` (up to 10 slides) using `INSTAGRAM_USER_ID` and `INSTAGRAM_ACCESS_TOKEN`. |
| `blog/management/commands/publish_next_instagram.py` | Django management command (`--dry-run`, `--random`) that selects the next published `Post` with `instagram_posted_at__isnull=True` (prioritizing posts `< 7 days` old, then random back-catalog), resolves S3 hero + `PostImage` gallery URLs, generates a Gemini caption, publishes single photo or carousel, and stamps `instagram_posted_at`. |
| `blog/migrations/0005_post_instagram_posted_at.py` | Django migration adding `Post.instagram_posted_at` (`DateTimeField(null=True, blank=True)`). |
| `templates/linkinbio.html` | Rewritten from Bootstrap 5 to Tailwind CSS v4 (`font-cardo`, `font-versailles`, `stone-*` palette, `dark:` mode variants) displaying a 3-column square photo grid of recipes and a `Visit theSlimFATTY.com →` CTA linking to `{% url 'home' %}?full_site=1`. |

> **Note on EB/Platform configs:** All other `.ebextensions/` (`01-django.config`, `02-django.config`, `alb-http-to-https-redirection-full.config`) and `.platform/nginx/conf.d/proxy.conf` files were already identical on `main`.

---

## 2. Modified Files on `main`

| File | Functional Changes Ported / Added |
| :--- | :--- |
| `blog/models.py` | Added `instagram_posted_at = models.DateTimeField(null=True, blank=True, help_text="Timestamp when this recipe was posted to Instagram.")` to `Post`. |
| `blog/views.py` | Imported `render`; updated `home(request)` with `?full_site=1` session bypass (`request.session['viewing_full_site'] = True`), `fbclid` / `instagram.com` referer detection, and `Instagram` user-agent redirect to `linkinbio`; added `linkinbio(request)` view (queries published posts with images ordered by `-instagram_posted_at`, falling back to `-created_on` if none have `instagram_posted_at` set). Preserved `main`'s `PostList.paginate_by = 8` and `search_autocomplete` untouched. |
| `blog/urls.py` | Imported `linkinbio` and added `path('linkinbio/', linkinbio, name = 'linkinbio')` before `<slug:slug>/`, preserving `search/autocomplete/`. |
| `requirements.txt` | Added `requests==2.34.2` and `google-genai==2.34.0`. |
| `templates/base.html` | Updated brand logo, donut logo, and desktop `Home` nav links to `{% url 'home' %}?full_site=1` so users can escape `/linkinbio/` session lock back to the full site. Preserved all Tailwind v4 markup, dark mode toggle logic, and `search_autocomplete`. |
| `the_slim_fatty/settings.py` | Added `APP_VERSION = '0.2.0-beta'` and registered `'blog.context_processors.app_version'` in `TEMPLATES[0]['OPTIONS']['context_processors']`. |
| `blog/context_processors.py` | Added `app_version(request)` context processor returning `{'APP_VERSION': getattr(settings, 'APP_VERSION', '')}`. |
| `templates/sidebar.html` | Replaced hardcoded `0.1.0-beta` with `{{ APP_VERSION }}`. |
| `static/css/dist/output.css` | Rebuilt Tailwind CSS v4 bundle so all utility classes used in `templates/linkinbio.html` are compiled. |

---

## 3. Files in `legacy-bootstrap` Intentionally Not Ported

- **Bootstrap static assets & templates:** `static/style.css`, `static/style_old.css`, `static/javascript/bs5-lightbox.js`, `static/javascript/index.js`, `static/javascript/scripts.js`, and Bootstrap versions of `templates/*.html` (superseded by Tailwind CSS v4 on `main`).
- **Scratch/backup copies:** `blog/urls copy.py`, `blog/views copy.py`.
- **Unrelated branch diffs:** `accounts/admin.py`, `.gitignore`, `make_backup.sh`.

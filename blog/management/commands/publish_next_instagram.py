import logging
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from blog.models import Post
from blog.services.caption import generate_caption
from blog.services.instagram import (
    publish_photo_to_instagram,
    publish_carousel_to_instagram,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Publishes next eligible recipe to Instagram feed (single photo or carousel)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Simulate without posting.")
        parser.add_argument("--random", action="store_true", help="Pick purely at random.")

    def handle(self, *args, **options):
        now = timezone.now()
        recent_threshold = now - timedelta(days=7)

        # 1. Base pool: published recipes not yet posted to IG
        eligible = Post.objects.filter(status=1, instagram_posted_at__isnull=True)

        if not eligible.exists():
            self.stdout.write(self.style.WARNING("No eligible recipes found in queue."))
            return

        candidate = None

        # 2. Priority check (<7 days)
        if not options["random"]:
            candidate = (
                eligible.filter(created_on__gte=recent_threshold)
                .order_by("-created_on")
                .first()
            )

        # 3. Fallback: random back-catalog
        if not candidate:
            candidate = eligible.order_by("?").first()

        self.stdout.write(f"Selected: '{candidate.title}' (ID: {candidate.id})")

        # 4. Resolve Ordered Image URLs (Hero + PostImage gallery)
        s3_base = "https://the-slim-fatty-bucket.s3.us-west-1.amazonaws.com"
        image_urls = []

        # Slide 1: Main hero image
        if candidate.image:
            image_urls.append(f"{s3_base}/{candidate.image.name.lstrip('/')}")

        # Slides 2+: Gallery images ordered by admin drag-and-drop order
        for gallery_item in candidate.postimage_set.all().order_by("order", "id"):
            if gallery_item.image:
                url = f"{s3_base}/{gallery_item.image.name.lstrip('/')}"
                if url not in image_urls:  # Deduplicate if hero was duplicated in gallery
                    image_urls.append(url)

        if not image_urls:
            self.stderr.write(self.style.ERROR(f"Post '{candidate.title}' has no valid images."))
            return

        # Cap at Meta's maximum limit of 10 slides
        image_urls = image_urls[:10]

        # 5. Build Caption Context via Gemini
        description = str(candidate.intro or candidate.meta_description or "")
        recipe_context = str(candidate.recipe or "")[:500]

        self.stdout.write("Generating caption via Gemini...")
        caption = generate_caption(
            title=candidate.title,
            description=description,
            ingredients=recipe_context,
        )

        # 6. Dry Run Preview
        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("\n--- [CAROUSEL DRY RUN PREVIEW] ---"))
            self.stdout.write(f"Recipe ID:   {candidate.id}")
            self.stdout.write(f"Title:       {candidate.title}")
            self.stdout.write(f"Total Slides: {len(image_urls)}")
            for idx, u in enumerate(image_urls, start=1):
                self.stdout.write(f"  Slide {idx}: {u}")
            self.stdout.write(f"\nCaption:\n{caption}\n")
            return

        # 7. Live Publish (Carousel vs Single Photo)
        try:
            if len(image_urls) > 1:
                self.stdout.write(f"Publishing {len(image_urls)}-slide carousel to Instagram...")
                result = publish_carousel_to_instagram(image_urls=image_urls, caption=caption)
            else:
                self.stdout.write("Publishing single photo to Instagram...")
                result = publish_photo_to_instagram(image_url=image_urls[0], caption=caption)

            candidate.instagram_posted_at = now
            candidate.save(update_fields=["instagram_posted_at"])

            self.stdout.write(
                self.style.SUCCESS(
                    f"Successfully published '{candidate.title}'! Meta Post ID: {result.get('id')}"
                )
            )
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Failed to publish to Instagram: {e}"))

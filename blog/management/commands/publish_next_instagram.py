import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from blog.models import Post
from blog.services.instagram import publish_post_to_instagram

logger = logging.getLogger(__name__)


def select_next_instagram_post(now=None, *, random_mode: bool = False):
    """
    Two-tier selector for the scheduled Instagram cron:
      - Tier 1 (Priority Queue): Scheduled posts (status=2) marked post_to_instagram=True,
        instagram_posted_at__isnull=True, ordered by (ig_queue_order, created_on, id).
      - Tier 2 (Dead-Zone Fallback): Only when Tier 1 is empty, selects an unposted
        published post (status=1, post_to_instagram=True, instagram_posted_at__isnull=True),
        prioritizing posts created within the last 7 days (unless random_mode=True),
        then falling back to random back-catalog.

    Returns:
        (Post | None, str | None): (candidate, tier_label)
    """
    now = now or timezone.now()

    # Tier 1: Priority Queue (Scheduled posts queued for Tue/Thu/Sun cron release)
    tier1_candidate = (
        Post.objects.filter(
            status=2,
            post_to_instagram=True,
            instagram_posted_at__isnull=True,
        )
        .order_by("ig_queue_order", "created_on", "id")
        .first()
    )
    if tier1_candidate is not None:
        return tier1_candidate, "tier1_priority_queue"

    # Tier 2: Dead-Zone Fallback (already-published unposted posts)
    eligible = Post.objects.filter(
        status=1,
        post_to_instagram=True,
        instagram_posted_at__isnull=True,
    )
    if not eligible.exists():
        return None, None

    candidate = None
    if not random_mode:
        recent_threshold = now - timedelta(days=7)
        candidate = (
            eligible.filter(created_on__gte=recent_threshold)
            .order_by("-created_on")
            .first()
        )

    if candidate is None:
        candidate = eligible.order_by("?").first()

    return candidate, "tier2_dead_zone_fallback"


class Command(BaseCommand):
    help = "Publishes next eligible recipe to Instagram feed (Tier 1 priority queue -> Tier 2 fallback)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Simulate without posting.")
        parser.add_argument("--random", action="store_true", help="Pick Tier 2 fallback purely at random.")

    def handle(self, *args, **options):
        now = timezone.now()
        candidate, tier = select_next_instagram_post(now=now, random_mode=options["random"])

        if candidate is None:
            self.stdout.write(self.style.WARNING("No eligible recipes found in queue."))
            return

        is_tier1 = tier == "tier1_priority_queue"
        self.stdout.write(
            f"Selected [{tier}]: '{candidate.title}' (ID: {candidate.id}, queue_order={candidate.ig_queue_order})"
        )

        try:
            result = publish_post_to_instagram(
                candidate,
                dry_run=options["dry_run"],
                mark_published=is_tier1,
                fast_failover=False,
            )
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Failed to publish to Instagram: {e}"))
            return

        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("\n--- [CAROUSEL DRY RUN PREVIEW] ---"))
            self.stdout.write(f"Tier:           {tier}")
            self.stdout.write(f"Recipe ID:      {candidate.id}")
            self.stdout.write(f"Title:          {candidate.title}")
            self.stdout.write(f"Caption Source: {result['caption_source']}")
            self.stdout.write(f"Total Slides:   {result['slides']}")
            for idx, u in enumerate(result["image_urls"], start=1):
                self.stdout.write(f"  Slide {idx}: {u}")
            self.stdout.write(f"\nCaption:\n{result['caption']}\n")
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully published '{candidate.title}' ({result['slides']} slide(s), "
                f"caption={result['caption_source']})! Meta Post ID: {result.get('id')}"
            )
        )

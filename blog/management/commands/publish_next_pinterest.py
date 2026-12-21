import json
import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from blog.models import Post
from blog.services.pinterest import publish_post_to_pinterest

logger = logging.getLogger(__name__)


def select_next_pinterest_post(now=None, *, random_mode: bool = False):
    """
    Selector for the independent Mon/Wed/Sat Pinterest API v5 cron:
      - Only considers already-published posts (status=1) with post_to_pinterest=True
        and pinterest_posted_at__isnull=True. Never touches status=2 (Scheduled) posts.
      - When random_mode=True, picks an eligible post at random.
      - Otherwise:
          1. Prioritizes recently published posts (created within the last 14 days, newest first).
          2. Falls back to oldest-first FIFO backlog ordered by (created_on, id).

    Returns:
        (Post | None, str | None): (candidate, selection_tier)
    """
    now = now or timezone.now()

    eligible = Post.objects.filter(
        status=1,
        post_to_pinterest=True,
        pinterest_posted_at__isnull=True,
    )
    if not eligible.exists():
        return None, None

    if random_mode:
        return eligible.order_by("?").first(), "random_backlog"

    recent_threshold = now - timedelta(days=14)
    recent_candidate = (
        eligible.filter(created_on__gte=recent_threshold)
        .order_by("-created_on", "-id")
        .first()
    )
    if recent_candidate is not None:
        return recent_candidate, "recent_published"

    fifo_candidate = eligible.order_by("created_on", "id").first()
    return fifo_candidate, "fifo_backlog"


class Command(BaseCommand):
    help = "Publishes the next eligible live recipe to Pinterest via API v5 (14-day recent -> oldest-first FIFO)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Simulate without uploading to S3 or calling Pinterest.")
        parser.add_argument("--random", action="store_true", help="Pick an unpinned published recipe at random.")
        parser.add_argument("--post-id", type=int, default=None, help="Target a specific published Post ID.")

    def handle(self, *args, **options):
        now = timezone.now()
        post_id = options["post_id"]

        if post_id is not None:
            candidate = Post.objects.filter(pk=post_id, status=1).first()
            tier = "explicit_post_id"
            if candidate is None:
                self.stderr.write(
                    self.style.ERROR(f"Published post with ID {post_id} not found.")
                )
                return
        else:
            candidate, tier = select_next_pinterest_post(
                now=now,
                random_mode=options["random"],
            )

        if candidate is None:
            self.stdout.write(self.style.WARNING("No eligible recipes found for Pinterest."))
            return

        self.stdout.write(
            f"Selected [{tier}]: '{candidate.title}' (ID: {candidate.id}, slug={candidate.slug})"
        )

        try:
            result = publish_post_to_pinterest(
                candidate,
                dry_run=options["dry_run"],
            )
        except Exception as exc:
            logger.error("Failed to publish Post %s to Pinterest: %s", candidate.id, exc)
            self.stderr.write(self.style.ERROR(f"Failed to publish to Pinterest: {exc}"))
            return

        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("\n--- [PINTEREST API V5 DRY RUN PREVIEW] ---"))
            self.stdout.write(f"Tier:         {tier}")
            self.stdout.write(f"Recipe ID:    {candidate.id}")
            self.stdout.write(f"Title:        {result['title']}")
            self.stdout.write(f"Board ID:     {result['board_id']}")
            self.stdout.write(f"Link:         {result['link']}")
            self.stdout.write(f"Total Slides: {result['slides']}")
            for idx, u in enumerate(result["image_urls"], start=1):
                self.stdout.write(f"  Slide {idx}: {u}")
            self.stdout.write(f"\nPayload JSON:\n{json.dumps(result['payload'], indent=2)}\n")
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully pinned '{candidate.title}' ({result['slides']} slide(s), "
                f"Board: {result['board_id']})! Pinterest Pin ID: {result.get('id')}"
            )
        )

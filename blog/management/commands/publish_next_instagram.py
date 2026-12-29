import logging
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from blog.models import Post
from blog.services.instagram import (
    INSTAGRAM_CRON_LOCK_KEY,
    pg_advisory_lock,
    publish_post_to_instagram,
)

logger = logging.getLogger(__name__)

DEFAULT_MIN_INTERVAL_HOURS = 12


def find_recent_instagram_post(now=None, *, min_interval_hours: float = DEFAULT_MIN_INTERVAL_HOURS):
    """Return the most recently cron-published Post within min_interval_hours, or None."""
    if min_interval_hours <= 0:
        return None
    now = now or timezone.now()
    cutoff = now - timedelta(hours=min_interval_hours)
    return (
        Post.objects.filter(
            instagram_post_source="cron",
            instagram_posted_at__gte=cutoff,
        )
        .order_by("-instagram_posted_at")
        .first()
    )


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
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Bypass the recent-publish cooldown window.",
        )
        parser.add_argument(
            "--min-interval-hours",
            type=float,
            default=DEFAULT_MIN_INTERVAL_HOURS,
            help=(
                f"Skip scheduled publish if any post was published to Instagram within this many hours "
                f"(default: {DEFAULT_MIN_INTERVAL_HOURS}). Set to 0 to disable."
            ),
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        force = options["force"]
        min_interval_hours = options["min_interval_hours"]

        if min_interval_hours < 0:
            raise CommandError("--min-interval-hours must be >= 0.")

        if dry_run:
            self._run_publish(
                dry_run=True,
                force=force,
                random_mode=options["random"],
                min_interval_hours=min_interval_hours,
            )
            return

        with pg_advisory_lock(INSTAGRAM_CRON_LOCK_KEY) as locked:
            if not locked:
                msg = "Another Instagram publish run is already in progress; skipping."
                logger.info(msg)
                self.stdout.write(self.style.WARNING(msg))
                return

            self._run_publish(
                dry_run=False,
                force=force,
                random_mode=options["random"],
                min_interval_hours=min_interval_hours,
            )

    def _run_publish(self, *, dry_run: bool, force: bool, random_mode: bool, min_interval_hours: float):
        now = timezone.now()

        if not dry_run and not force:
            recent_post = find_recent_instagram_post(now=now, min_interval_hours=min_interval_hours)
            if recent_post is not None:
                msg = (
                    f"Skipping scheduled Instagram publish: Post #{recent_post.id} "
                    f"('{recent_post.title}') was already published at "
                    f"{recent_post.instagram_posted_at.isoformat()} "
                    f"(within {min_interval_hours:g}h cooldown window)."
                )
                logger.info(msg)
                self.stdout.write(self.style.WARNING(msg))
                return

        candidate, tier = select_next_instagram_post(now=now, random_mode=random_mode)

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
                dry_run=dry_run,
                mark_published=is_tier1,
                fast_failover=False,
                source="cron",
            )
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Failed to publish to Instagram: {e}"))
            return

        if dry_run:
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

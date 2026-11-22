from django.core.management.base import BaseCommand
from django.utils.text import slugify
from blog.models import Post, Tag

CORE_TAGS = [
    'sourdough', 'bread', 'savory', 'baking', 'garlic', 'herbs',
    'brownies', 'chocolate', 'gluten-free', 'mochi', 'sourdough-discard',
    'snack', 'crackers', 'sauce', 'bbq', 'condiment', 'easy',
    'pork', 'ribs', 'dinner', 'meat', 'cornbread', 'side-dish',
    'comfort-food', 'salad', 'bbq-side', 'crunchy', 'quick',
    'healthy', 'no-bake', 'refined-sugar-free', 'vegan', 'breakfast',
    'cookies', 'dessert', 'drinks', 'coffee', 'soup', 'stew',
    'chicken', 'beef', 'pasta', 'vegetarian', 'sweet'
]

POST_TAXONOMY = {
    'sundried-tomato-garlic-sourdough': {
        'category': 'breads-pastries',
        'tags': ['sourdough', 'bread', 'savory', 'baking', 'garlic'],
    },
    'rosemary-olive-sourdough': {
        'category': 'breads-pastries',
        'tags': ['sourdough', 'bread', 'savory', 'baking', 'herbs'],
    },
    'mochi-brownies': {
        'category': 'cookies-bars',
        'tags': ['brownies', 'chocolate', 'gluten-free', 'baking', 'mochi'],
    },
    'sourdough-discard-crackers': {
        'category': 'snacks-sweets',
        'tags': ['sourdough', 'sourdough-discard', 'snack', 'crackers', 'baking'],
    },
    'homemade-barbecue-sauce': {
        'category': 'sauces-condiments',
        'tags': ['sauce', 'bbq', 'condiment', 'easy'],
    },
    'easy-oven-baked-ribs': {
        'category': 'mains',
        'tags': ['pork', 'ribs', 'dinner', 'bbq', 'meat'],
    },
    'the-best-moist-cornbread': {
        'category': 'sides-salads',
        'tags': ['cornbread', 'side-dish', 'baking', 'comfort-food'],
    },
    'the-best-coleslaw': {
        'category': 'sides-salads',
        'tags': ['salad', 'side-dish', 'bbq-side', 'crunchy', 'quick'],
    },
    'healthy-chocolate-date-balls': {
        'category': 'snacks-sweets',
        'tags': ['healthy', 'no-bake', 'snack', 'chocolate', 'refined-sugar-free', 'vegan'],
    },
}


class Command(BaseCommand):
    help = 'Idempotently creates core tags and populates categories and tags for existing posts.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Populating core tags..."))
        tag_objects = {}
        created_count = 0
        for tag_name in CORE_TAGS:
            tag_slug = slugify(tag_name)
            tag, created = Tag.objects.get_or_create(
                slug=tag_slug,
                defaults={'name': tag_name}
            )
            tag_objects[tag_slug] = tag
            if created:
                created_count += 1
        self.stdout.write(self.style.SUCCESS(f"Core tags ready ({created_count} newly created, {len(tag_objects)} total)."))

        self.stdout.write(self.style.NOTICE("Assigning taxonomy to posts..."))
        updated_posts = 0

        for post in Post.objects.all():
            taxonomy = POST_TAXONOMY.get(post.slug)
            
            # If not an exact match by slug, attempt keyword matching
            if not taxonomy:
                for slug_key, data in POST_TAXONOMY.items():
                    if slug_key in post.slug or post.slug in slug_key:
                        taxonomy = data
                        break

            if taxonomy:
                post.category = taxonomy['category']
                post.save(update_fields=['category'])

                # Attach tags
                post_tags = []
                for tag_str in taxonomy['tags']:
                    tag_slug = slugify(tag_str)
                    tag, _ = Tag.objects.get_or_create(
                        slug=tag_slug,
                        defaults={'name': tag_str}
                    )
                    post_tags.append(tag)

                post.tags.set(post_tags)
                updated_posts += 1
                self.stdout.write(
                    f"  ✓ [{post.id}] '{post.title}': category='{post.category}', tags={[t.name for t in post_tags]}"
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f"  ? [{post.id}] '{post.title}' (slug: '{post.slug}'): no pre-set taxonomy found; category left as '{post.category}'.")
                )

        self.stdout.write(self.style.SUCCESS(f"Successfully processed taxonomy for {updated_posts} posts."))

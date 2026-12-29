import os
from django.conf import settings
from django.core.cache import cache
from django.db import models
from django.forms import ImageField
from django.utils.safestring import mark_safe
from django.utils.text import slugify

#                       NEW 7-2-26
import re
from django_prose_editor.fields import ProseEditorField, create_sanitizer

from django.urls import reverse


STATUS = (          #tuple
    (0, "Draft"),
    (2, "Scheduled"),
    (1, "Publish"),
)


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(max_length=60, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


#                       NEW 7-2-26
# Define your extension layout cleanly in one spot
LANDY_EXTENSIONS = {
    "Heading": {"levels": [2, 3, 4, 5, 6]},  # Corrected heading format per official docs
    "Paragraph": True,           # Standard paragraph text
    "Bold": True,                # Bold text
    "Italic": True,              # Italic text
    "Underline": True,           # Underline text
    "Strike": True,              # Strikethrough text
    "Subscript": True,           # Subscript numbers
    "Superscript": True,         # Superscript numbers
    "BulletList": True,          # Unordered bullet lists
    "OrderedList": True,         # Numbered lists
    "ListItem": True,            # Required for lists to render items
    "Blockquote": True,          # Pull quotes block formatting
    "Link": True,                # Clickable hyperlinks
    "HorizontalRule": True,      # Visual separation lines
    "History": True,             # Explicitly ensures Undo/Redo are locked in
    "HTML": True,                # 💻 THIS IS IT! The raw HTML toggle view button
}

# Create the official base sanitizer compiler
base_sanitizer = create_sanitizer(LANDY_EXTENSIONS)

# Add custom sanitization function to strip paragraph tags from list wrappers
def landy_custom_sanitizer(html_content):
    if not html_content:
        return ""
    # Process through standard nh3 protection rules first
    cleaned = base_sanitizer(html_content)

    # 1. Strip out the nested paragraphs inside <li> tags to clean the output layout
    cleaned = re.sub(r'<li>\s*<p>(.*?)</p>\s*</li>', r'<li>\1</li>', cleaned, flags=re.DOTALL)
    
    # 2. Strip explicit <u> tags when they wrap or are inside an <a> link tag
    cleaned = re.sub(r'(<a[^>]*>)\s*<u>(.*?)</u>\s*(</a>)', r'\1\2\3', cleaned, flags=re.DOTALL)
    cleaned = re.sub(r'<u>\s*(<a[^>]*>.*?</a>)\s*</u>', r'\1', cleaned, flags=re.DOTALL)
    
    return cleaned

# Create your models here.

class Post(models.Model):
    CATEGORY_CHOICES = (
        ('mains', 'Mains'),
        ('sides-salads', 'Sides & Salads'),
        ('soups-stews', 'Soups & Stews'),
        ('breads-pastries', 'Breads & Pastries'),
        ('breakfast', 'Breakfast'),
        ('cookies-bars', 'Cookies & Bars'),
        ('desserts', 'Desserts'),
        ('snacks-sweets', 'Snacks & No-Bake'),
        ('sauces-condiments', 'Sauces & Condiments'),
        ('drinks-coffee', 'Drinks & Coffee'),
    )

    INSTAGRAM_POST_SOURCE_CHOICES = (
        ('cron', 'Scheduled Cron'),
        ('manual', 'Manual / Admin'),
    )

    title = models.CharField(max_length=200, unique=True)
    slug = models.SlugField(max_length=200, unique=True)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='mains', db_index=True)
    tags = models.ManyToManyField(Tag, blank=True, related_name='posts')
    views = models.PositiveIntegerField(default=0)
    rating_sum = models.PositiveIntegerField(default=0)
    rating_count = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField(default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete= models.CASCADE, related_name='blog_posts')   # https://docs.djangoproject.com/en/4.1/topics/auth/customizing/#referencing-the-user-model ; https://stackoverflow.com/questions/24629705/django-using-get-user-model-vs-settings-auth-user-model
    updated_on = models.DateTimeField(auto_now=True)

    # Pass the custom function into the sanitize argument to catch and strip list formatting
    intro = ProseEditorField(               #NEW 7-2-26
        blank=True, 
        null=True, 
        extensions=LANDY_EXTENSIONS, 
        sanitize=landy_custom_sanitizer
    )     
    
    recipe = ProseEditorField(              #NEW 7-2-26
        blank=True, 
        null=True, 
        extensions=LANDY_EXTENSIONS, 
        sanitize=landy_custom_sanitizer
    )

    meta_description = models.CharField(max_length=150, blank=False) #new 5-2-23
    created_on = models.DateTimeField(auto_now_add=True)
    status = models.IntegerField(choices=STATUS, default=0)
    allow_ai_sampling = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name="Include in AI style pool",
        help_text="Uncheck if this post was AI-assisted so the draft generator doesn't sample from it.",
    )
    image = models.ImageField(upload_to='images', null=True, blank=False)
    image_alt = models.CharField(max_length=150, blank=True) #new 5-3-23
    post_to_instagram = models.BooleanField(
        default=True,
        help_text="Allow this recipe to be published to Instagram.",
    )
    ig_queue_order = models.PositiveIntegerField(
        default=100,
        db_index=True,
        help_text="Lower numbers post first when Status is Scheduled; ties break by oldest created date (FIFO).",
    )
    instagram_caption = models.TextField(
        blank=True,
        default="",
        help_text="Optional custom/pre-generated Instagram caption. Leave blank to auto-generate on publish.",
    )
    instagram_posted_at = models.DateTimeField(         #NEW 11-2-26
        null=True,
        blank=True,
        help_text="Timestamp when this recipe was posted to Instagram.",
    )
    instagram_post_source = models.CharField(
        max_length=16,
        choices=INSTAGRAM_POST_SOURCE_CHOICES,
        blank=True,
        default="",
        db_index=True,
        help_text="Origin of the Instagram publish (cron vs. manual/admin).",
    )
    post_to_pinterest = models.BooleanField(
        default=True,
        help_text="Allow this recipe to be published to Pinterest.",
    )
    pinterest_posted_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Timestamp when this recipe was pinned to Pinterest.",
    )
    pinterest_pin_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Pinterest API v5 Pin ID returned on publish.",
    )

    class Meta:
        ordering = ['-created_on']

    def __str__(self):
        return self.title
    
    def get_absolute_url(self):
        # return reverse('post_detail', args=[str(self.id)])
        return reverse('post_detail', args=[str(self.slug)])

    @property
    def average_rating(self):
        if self.rating_count > 0:
            return round(self.rating_sum / self.rating_count, 1)
        return 0

def post_image_upload_to(instance, filename):
    base_name = os.path.basename(filename)
    stem, ext = os.path.splitext(base_name)
    storage = instance.image.storage
    candidate = f"images/{stem}{ext}"
    if not storage.exists(candidate):
        return candidate
    clean_stem = re.sub(r"_v\d+$", "", stem)
    version = 2
    while True:
        candidate = f"images/{clean_stem}_v{version}{ext}"
        if not storage.exists(candidate):
            return candidate
        version += 1


class PostImage(models.Model):
    post = models.ForeignKey(Post, default=None, on_delete=models.CASCADE)
    image = models.ImageField(upload_to=post_image_upload_to, null=True, blank=True)
    image_alt = models.CharField(max_length=150, blank=True) #new 5-3-23
    order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ['order', 'id']

    def save(self, *args, **kwargs):
        old_name = None
        if self.pk:
            old_name = (
                PostImage.objects.filter(pk=self.pk)
                .values_list('image', flat=True)
                .first()
            )
        super().save(*args, **kwargs)
        new_name = self.image.name if self.image else None
        for name in {old_name, new_name}:
            if name:
                cache.delete(f"postimg_dims:{name}")

    def delete(self, *args, **kwargs):
        old_name = self.image.name if self.image else None
        result = super().delete(*args, **kwargs)
        if old_name:
            cache.delete(f"postimg_dims:{old_name}")
        return result

    def __str__(self):
        return self.post.title


class PostRating(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='ratings')
    ip_hash = models.CharField(max_length=64)
    rating = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['post', 'ip_hash'],
                name='unique_post_ip_rating',
            ),
        ]

    def __str__(self):
        return f"{self.post.title} ({self.rating}/5)"

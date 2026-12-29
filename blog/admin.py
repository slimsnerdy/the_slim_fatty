import json
import logging
import os

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.views.main import ChangeList
from django.contrib.auth.models import Group
from django.contrib.sites.models import Site
from django.db import models
from django.db.models import Count, Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from .models import Post, PostImage, Tag
from .services.caption import generate_caption
from .services.instagram import publish_post_to_instagram
from .services.post_ai import generate_post_fields

logger = logging.getLogger(__name__)


def _render_thumbnail(image_field, size=64):
    if image_field:
        return format_html(
            '<img src="{}" data-full-src="{}" class="tsf-admin-thumb" style="width: {}px; height: {}px; object-fit: cover; border-radius: 0; display: block;" alt="" />',
            image_field.url,
            image_field.url,
            size,
            size,
        )
    return format_html(
        '<span class="tsf-admin-thumb-empty" style="width: {}px; height: {}px;">No image</span>',
        size,
        size,
    )


class CoverImageWidget(forms.FileInput):
    def render(self, name, value, attrs=None, renderer=None):
        merged_attrs = {**(attrs or {}), 'class': 'tsf-hidden-file-input'}
        input_html = super().render(name, value, attrs=merged_attrs, renderer=renderer)
        has_file = bool(value and getattr(value, 'url', None))
        thumb_html = _render_thumbnail(value if has_file else None, size=110)
        btn_label = 'Replace' if has_file else 'Choose Image'
        filename = (
            os.path.basename(getattr(value, 'name', '') or '')
            if has_file
            else 'No file chosen'
        )
        input_id = merged_attrs.get('id') or f'id_{name}'
        return format_html(
            '<div class="tsf-cover-image-widget">'
            '<div class="tsf-cover-preview">{}</div>'
            '<div class="tsf-cover-controls">'
            '<label for="{}" class="tsf-file-btn">{}</label>'
            '<span class="tsf-file-caption">{}</span>'
            '{}'
            '</div>'
            '</div>',
            thumb_html,
            input_id,
            btn_label,
            filename,
            input_html,
        )


class GalleryFileInput(forms.FileInput):
    def render(self, name, value, attrs=None, renderer=None):
        merged_attrs = {**(attrs or {}), 'class': 'tsf-hidden-file-input'}
        input_html = super().render(name, value, attrs=merged_attrs, renderer=renderer)
        has_file = bool(value and getattr(value, 'url', None))
        btn_label = 'Replace' if has_file else 'Choose Image'
        filename = (
            os.path.basename(getattr(value, 'name', '') or '')
            if has_file
            else ''
        )
        input_id = merged_attrs.get('id') or f'id_{name}'
        return format_html(
            '<div class="tsf-inline-file-controls">'
            '<label for="{}" class="tsf-file-btn tsf-file-btn--sm">{}</label>'
            '<span class="tsf-file-caption tsf-inline-file-caption">{}</span>'
            '{}'
            '</div>',
            input_id,
            btn_label,
            filename,
            input_html,
        )


class PostAdminForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = '__all__'
        labels = {
            'image': 'Cover Image',
            'image_alt': 'Cover Image Alt',
        }
        help_texts = {
            'image': 'Required. Main photo shown on recipe cards and at the top of the post.',
            'status': (
                'Draft = work in progress · Scheduled = posts on next Tue/Thu/Sun 11:00 AM cron · '
                'Publish = live on site now (and IG if checked).'
            ),
        }
        widgets = {
            'image': CoverImageWidget(attrs={'accept': 'image/*'}),
            'meta_description': forms.Textarea(
                attrs={'rows': 2, 'class': 'tsf-wide-meta-input'}
            ),
            'image_alt': forms.Textarea(
                attrs={'rows': 2, 'class': 'tsf-wide-meta-input'}
            ),
            'instagram_caption': forms.Textarea(
                attrs={'rows': 5, 'class': 'tsf-wide-meta-input'}
            ),
        }


class TagChangeList(ChangeList):
    def get_filters_params(self, params=None):
        lookup_params = super().get_filters_params(params)
        lookup_params.pop('sort', None)
        return lookup_params


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}
    change_list_template = 'admin/blog/tag/change_list.html'

    def get_changelist(self, request, **kwargs):
        return TagChangeList

    def get_ordering(self, request):
        if request.GET.get('sort') == 'newest':
            return ('-id',)
        return super().get_ordering(request)

    def changelist_view(self, request, extra_context=None):
        is_newest = request.GET.get('sort') == 'newest'
        params = request.GET.copy()
        params.pop('p', None)
        if is_newest:
            params.pop('sort', None)
        else:
            params['sort'] = 'newest'
        query = params.urlencode()
        extra_context = {
            **(extra_context or {}),
            'is_newest_sort': is_newest,
            'toggle_sort_url': f'?{query}' if query else request.path,
        }
        return super().changelist_view(request, extra_context=extra_context)


class PostImageInline(admin.TabularInline):
    model = PostImage
    verbose_name = 'Gallery Image'
    verbose_name_plural = 'Gallery'
    extra = 0
    fields = ('drag_handle', 'image_preview', 'image', 'image_alt', 'order')
    readonly_fields = ('drag_handle', 'image_preview')
    ordering = ('order', 'id')
    formfield_overrides = {
        models.ImageField: {'widget': GalleryFileInput(attrs={'accept': 'image/*'})},
    }

    @admin.display(description='')
    def drag_handle(self, obj):
        return mark_safe(
            '<span class="tsf-drag-handle" title="Drag to reorder" aria-label="Drag to reorder">⋮⋮</span>'
        )

    @admin.display(description='Preview')
    def image_preview(self, obj):
        return _render_thumbnail(obj.image, size=110)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    form = PostAdminForm
    change_form_template = 'admin/blog/post/change_form.html'
    list_display = (
        'title',
        'image_preview',
        'category',
        'is_featured',
        'status_badge',
        'allow_ai_sampling',
        'ig_status',
        'pin_status',
        'views',
        'gallery_count',
        'created_on',
    )
    list_editable = ('category', 'is_featured')
    list_filter = ('status', 'category', 'is_featured', 'allow_ai_sampling', 'post_to_instagram', 'post_to_pinterest')
    search_fields = ['title']
    prepopulated_fields = {'slug': ('title',)}
    autocomplete_fields = ('tags',)
    inlines = [PostImageInline]
    fieldsets = (
        (
            None,
            {
                'fields': (
                    'title',
                    'slug',
                    'category',
                    'tags',
                    'is_featured',
                    'author',
                    'image',
                    'image_alt',
                    'intro',
                    'recipe',
                    'meta_description',
                    'views',
                ),
            },
        ),
        (
            'Instagram',
            {
                'classes': ('tsf-instagram-fieldset',),
                'fields': (
                    'post_to_instagram',
                    'ig_queue_order',
                    'instagram_caption',
                    'instagram_posted_at',
                ),
            },
        ),
        (
            'Pinterest',
            {
                'classes': ('tsf-pinterest-fieldset',),
                'fields': (
                    'post_to_pinterest',
                    'pinterest_posted_at',
                    'pinterest_pin_id',
                ),
            },
        ),
        (
            'Publishing',
            {
                'classes': ('tsf-publishing-fieldset',),
                'fields': ('status', 'allow_ai_sampling'),
            },
        ),
    )
    readonly_fields = (
        'views',
        'instagram_posted_at',
        'instagram_post_source',
        'pinterest_posted_at',
        'pinterest_pin_id',
    )

    class Media:
        js = (
            'admin/js/post_gallery_manager.js',
            'admin/js/post_ai_assistant.js',
        )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and obj.status == 1:
            updated = []
            for name, opts in fieldsets:
                if name == 'Instagram':
                    fields = tuple(f for f in opts['fields'] if f != 'post_to_instagram')
                    updated.append((name, {**opts, 'fields': fields}))
                else:
                    updated.append((name, opts))
            return tuple(updated)
        return fieldsets

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_gallery_count=Count('postimage'))

    @admin.display(description='Gallery', ordering='_gallery_count')
    def gallery_count(self, obj):
        return getattr(obj, '_gallery_count', obj.postimage_set.count())

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        if obj.status == 1:
            return mark_safe('<span class="tsf-status-badge is-published">Publish</span>')
        if obj.status == 2:
            return mark_safe('<span class="tsf-status-badge is-scheduled">Scheduled</span>')
        return mark_safe('<span class="tsf-status-badge is-draft">Draft</span>')

    @admin.display(description='IG', ordering='instagram_posted_at')
    def ig_status(self, obj):
        if obj.instagram_posted_at:
            return mark_safe('<span class="tsf-ig-badge is-posted">Posted</span>')
        if obj.status == 2 and obj.post_to_instagram:
            return format_html(
                '<span class="tsf-ig-badge is-queued">Scheduled #{}</span>',
                obj.ig_queue_order,
            )
        return mark_safe('<span class="tsf-ig-badge is-idle">—</span>')

    @admin.display(description='Pin', ordering='pinterest_posted_at')
    def pin_status(self, obj):
        if obj.pinterest_posted_at:
            return mark_safe('<span class="tsf-ig-badge is-posted">Pinned</span>')
        if obj.status == 1 and obj.post_to_pinterest:
            return mark_safe('<span class="tsf-ig-badge is-queued">Queued</span>')
        return mark_safe('<span class="tsf-ig-badge is-idle">—</span>')

    @admin.display(description='Cover')
    def image_preview(self, obj):
        return _render_thumbnail(obj.image, size=64)

    def view_on_site(self, obj):
        return obj.get_absolute_url()

    def get_urls(self):
        custom_urls = [
            path(
                'generate-ai/',
                self.admin_site.admin_view(self.generate_ai_view),
                name='blog_post_generate_ai',
            ),
            path(
                'ig-preview-caption/',
                self.admin_site.admin_view(self.ig_preview_caption_view),
                name='blog_post_ig_preview_caption',
            ),
            path(
                '<int:post_id>/ig-force-post/',
                self.admin_site.admin_view(self.ig_force_post_view),
                name='blog_post_ig_force_post',
            ),
        ]
        return custom_urls + super().get_urls()

    def generate_ai_view(self, request):
        if request.method != 'POST':
            return JsonResponse({'error': 'Method not allowed.'}, status=405)

        if not (self.has_change_permission(request) or self.has_add_permission(request)):
            return JsonResponse({'error': 'Permission denied.'}, status=403)

        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        title = str(payload.get('title') or '').strip()
        recipe_html = str(payload.get('recipe_html') or '').strip()
        existing_intro = str(payload.get('existing_intro') or '').strip()
        author_notes = str(payload.get('author_notes') or '').strip()
        category = str(payload.get('category') or '').strip()
        raw_post_id = payload.get('post_id')
        exclude_post_id = None
        if raw_post_id not in (None, ''):
            try:
                exclude_post_id = int(raw_post_id)
            except (TypeError, ValueError):
                exclude_post_id = None

        try:
            result = generate_post_fields(
                title=title,
                recipe_html=recipe_html,
                existing_intro=existing_intro,
                author_notes=author_notes,
                category=category,
                exclude_post_id=exclude_post_id,
                regenerate=bool(payload.get('regenerate')),
            )
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        except RuntimeError as exc:
            return JsonResponse({'error': str(exc)}, status=503)

        return JsonResponse(result)

    def ig_preview_caption_view(self, request):
        if request.method != 'POST':
            return JsonResponse({'error': 'Method not allowed.'}, status=405)

        if not (self.has_change_permission(request) or self.has_add_permission(request)):
            return JsonResponse({'error': 'Permission denied.'}, status=403)

        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        title = str(payload.get('title') or '').strip()
        if not title:
            return JsonResponse({'error': 'Please enter a recipe title first.'}, status=400)

        intro_html = str(payload.get('intro_html') or '').strip()
        recipe_html = str(payload.get('recipe_html') or '').strip()
        raw_tags = payload.get('tags') or []
        tags = [str(t).strip() for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) else []

        caption = generate_caption(
            title=title,
            description=intro_html,
            ingredients=recipe_html[:500],
            tags=tags or None,
            fast_failover=True,
        )
        return JsonResponse({'caption': caption})

    def ig_force_post_view(self, request, post_id):
        if request.method != 'POST':
            return JsonResponse({'error': 'Method not allowed.'}, status=405)

        if not self.has_change_permission(request):
            return JsonResponse({'error': 'Permission denied.'}, status=403)

        post = get_object_or_404(Post, pk=post_id)
        if post.status != 1:
            return JsonResponse(
                {'error': 'Publish to site first before posting to Instagram.'},
                status=400,
            )
        if post.instagram_posted_at is not None:
            return JsonResponse(
                {'error': 'Already posted to Instagram.'},
                status=400,
            )

        try:
            result = publish_post_to_instagram(
                post,
                dry_run=False,
                mark_published=False,
                fast_failover=True,
                source='manual',
            )
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        except Exception as exc:
            logger.error(f"Post to Instagram Now failed for Post {post.pk}: {exc}")
            return JsonResponse({'error': str(exc)}, status=502)

        posted_at_display = formats.date_format(
            timezone.localtime(result['posted_at']),
            'DATETIME_FORMAT',
        )
        return JsonResponse(
            {
                'id': result.get('id'),
                'slides': result['slides'],
                'caption': result['caption'],
                'posted_at': posted_at_display,
            }
        )

    def save_model(self, request, obj, form, change):
        prev_status = None
        if change and obj.pk:
            prev_status = (
                Post.objects.filter(pk=obj.pk)
                .values_list('status', flat=True)
                .first()
            )
        obj._tsf_prev_status = prev_status
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        post = form.instance
        bulk_files = request.FILES.getlist('bulk_gallery_images')
        if bulk_files:
            max_order = (
                PostImage.objects.filter(post=post)
                .aggregate(max_order=Max('order'))
                .get('max_order')
                or 0
            )
            for idx, uploaded in enumerate(bulk_files, start=1):
                PostImage.objects.create(
                    post=post,
                    image=uploaded,
                    order=max_order + idx,
                )

        # Publish Now: only trigger for new Published posts or Draft/Scheduled -> Publish transitions
        prev_status = getattr(post, '_tsf_prev_status', None)
        is_newly_published = (not change) or (prev_status != 1)
        if (
            is_newly_published
            and post.status == 1
            and post.post_to_instagram
            and post.instagram_posted_at is None
        ):
            try:
                result = publish_post_to_instagram(
                    post,
                    dry_run=False,
                    mark_published=False,
                    fast_failover=True,
                    source='manual',
                )
                self.message_user(
                    request,
                    f"Published to Instagram ({result['slides']} slide(s), Meta Post ID: {result.get('id')}).",
                    level=messages.SUCCESS,
                )
            except Exception as exc:
                logger.warning(f"Publish Now to Instagram failed for Post {post.pk}: {exc}")
                self.message_user(
                    request,
                    f"Post saved, but Instagram publish failed: {exc}. You can retry with Post to Instagram Now.",
                    level=messages.WARNING,
                )


@admin.register(PostImage)
class PostImageAdmin(admin.ModelAdmin):
    list_display = ('get_title', 'order', 'image_preview')
    list_filter = ('post',)
    ordering = ('post__title', 'order', 'id')
    readonly_fields = ('image_preview',)

    def has_module_permission(self, request):
        return False

    @admin.display(description='Preview')
    def image_preview(self, obj):
        return _render_thumbnail(obj.image, size=64)

    @admin.display(description='Title', ordering='post__title')
    def get_title(self, obj):
        return obj.post.title


for _model in (Group, Site):
    try:
        admin.site.unregister(_model)
    except admin.sites.NotRegistered:
        pass


_orig_get_app_list = admin.site.get_app_list


def _tsf_get_app_list(request, app_label=None):
    app_list = _orig_get_app_list(request, app_label=app_label)
    app_priority = {'blog': 0}
    blog_model_priority = {'Post': 0, 'Tag': 1, 'PostImage': 2}
    hidden_models = {('accounts', 'CustomSite'), ('sites', 'Site'), ('auth', 'Group')}

    filtered_apps = []
    for app in app_list:
        label = app.get('app_label')
        app['models'] = [
            m for m in app.get('models', [])
            if (label, m.get('object_name')) not in hidden_models
        ]
        if not app['models']:
            continue
        if label == 'blog':
            app['models'].sort(
                key=lambda m: (
                    blog_model_priority.get(m.get('object_name'), 99),
                    m.get('name', ''),
                )
            )
        filtered_apps.append(app)

    filtered_apps.sort(
        key=lambda app: (app_priority.get(app.get('app_label'), 1), app.get('name', ''))
    )
    return filtered_apps


if admin.site.get_app_list is not _tsf_get_app_list:
    admin.site.get_app_list = _tsf_get_app_list

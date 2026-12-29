import json
import os
from django.contrib.auth import get_user_model
from django.views import generic
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import F, Q, Case, When, Value, IntegerField, Count, Min
from .models import Post, PostImage, Tag
from .services.ratings import get_client_ip_hash, is_rating_throttled, record_post_rating
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404, JsonResponse
from environs import Env

from django import forms

env = Env()
# env.read_env()


def get_writer():
    return os.environ.get('RDS_USERNAME') or env.str('DB_USER', default='postgres')


LEGACY_AUTHOR_REDIRECTS = {
    'kitty': 'nicole',
    'lobot': 'andy',
}

AUTHOR_PROFILES = {
    'nicole': {
        'name': 'Nicole',
        'slug': 'nicole',
        'bio': (
            "The baker and cook behind the Slim FATTY—making and baking every dish from "
            "scratch behind the curtain like Joe Cool, from classic American comfort food "
            "to Armenian, Lebanese, and Persian family favorites."
        ),
        'other_author_name': 'Andy',
        'other_author_slug': 'andy',
    },
    'andy': {
        'name': 'Andy',
        'slug': 'andy',
        'bio': (
            "The photographer and developer behind the Slim FATTY—shooting every photo, "
            "building the Python kitchen, and occasionally sneaking a recipe of his own "
            "onto the menu."
        ),
        'other_author_name': 'Nicole',
        'other_author_slug': 'nicole',
    },
}


def resolve_author_identity(author_user, writer=None):
    if writer is None:
        writer = get_writer()
    username = (getattr(author_user, 'username', '') or str(author_user or '')).strip()
    username_lower = username.lower()
    writer_lower = (writer or '').strip().lower()

    if username_lower in {writer_lower, 'nicole', 'kitty'}:
        return ('Nicole', 'nicole')
    if username_lower in {'andy', 'lobot'}:
        return ('Andy', 'andy')
    return (username, username_lower)

class SearchForm(forms.Form):
    q = forms.CharField(widget=forms.TextInput(attrs={'class': 'form-control me-2', 'placeholder': 'find a recipe! 😋'}), required=True,)

# Create your views here.
    
class PostList(generic.ListView):
    queryset = Post.objects.filter(status=1).order_by('-created_on')
    paginate_by = 8
    template_name = 'index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['writer'] = get_writer()  # Set the value of the variable
        return context

class PostDetail(generic.DetailView):
    model = Post
    template_name = 'post_detail.html'

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        post = self.object
        if not request.user.is_staff:
            Post.objects.filter(pk=post.pk).update(views=F('views') + 1)
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)
    
    def get_context_data(self, **kwargs):
        # Call the base implementation first to get a context
        context = super().get_context_data(**kwargs)
        post = self.object

        image_qs = list(
            PostImage.objects.filter(post__slug=self.kwargs.get('slug')).order_by('order', 'id')
        )
        context['image_list'] = image_qs
        writer = get_writer()
        context['writer'] = writer  # Set the value of the variable
        author_name, author_slug = resolve_author_identity(post.author, writer)
        context['post_author_name'] = author_name
        context['post_author_slug'] = author_slug

        def _get_image_dims(field_file):
            if not field_file or not field_file.name:
                return (4, 3)
            cache_key = f"postimg_dims:{field_file.name}"
            dims = cache.get(cache_key)
            if dims is not None:
                return dims
            try:
                w, h = field_file.width, field_file.height
                if w and h:
                    dims = (int(w), int(h))
                    cache.set(cache_key, dims, timeout=86400)
                    return dims
            except Exception:
                pass
            return (4, 3)

        raw_items = []
        for img in image_qs:
            if not img.image:
                continue
            w, h = _get_image_dims(img.image)
            raw_items.append({
                'obj': img,
                'width': w,
                'height': h,
                'is_portrait': h > w,
                'aspect_ratio': round(w / h, 6),
            })

        n = len(raw_items)
        if n == 0:
            chunks = []
        elif n == 1:
            chunks = [raw_items]
        elif n % 2 == 1 and n >= 3 and raw_items[-1]['is_portrait']:
            chunks = [raw_items[i:i + 2] for i in range(0, n - 3, 2)] + [raw_items[-3:]]
        else:
            chunks = [raw_items[i:i + 2] for i in range(0, n, 2)]

        base_idx = 1 if post.image else 0
        next_slide_idx = base_idx
        gallery_rows = []
        ordered_gallery_images = []

        for chunk in chunks:
            for it in chunk:
                it['slide_index'] = next_slide_idx
                next_slide_idx += 1
                ordered_gallery_images.append(it['obj'])
            if len(chunk) >= 2:
                row_type = 'multi'
            elif chunk[0]['is_portrait']:
                row_type = 'single_portrait'
            else:
                row_type = 'single_landscape'
            gallery_rows.append({'type': row_type, 'items': chunk})

        context['image_list'] = ordered_gallery_images
        context['gallery_rows'] = gallery_rows

        published_posts = Post.objects.filter(status=1).only('id', 'title', 'slug', 'created_on')
        context['prev_post'] = (
            published_posts.filter(
                Q(created_on__lt=post.created_on)
                | Q(created_on=post.created_on, pk__lt=post.pk)
            )
            .order_by('-created_on', '-pk')
            .first()
        )
        context['next_post'] = (
            published_posts.filter(
                Q(created_on__gt=post.created_on)
                | Q(created_on=post.created_on, pk__gt=post.pk)
            )
            .order_by('created_on', 'pk')
            .first()
        )

        tag_ids = list(post.tags.values_list('id', flat=True))
        related_qs = (
            Post.objects.filter(status=1)
            .exclude(pk=post.pk)
            .only('id', 'title', 'slug', 'image', 'image_alt', 'rating_sum', 'rating_count', 'created_on')
            .annotate(
                same_category=Case(
                    When(category=post.category, then=Value(1)),
                    default=Value(0),
                    output_field=IntegerField(),
                ) if post.category else Value(0, output_field=IntegerField()),
                shared_tags=Count(
                    'tags',
                    filter=Q(tags__in=tag_ids),
                    distinct=True,
                ) if tag_ids else Value(0, output_field=IntegerField()),
            )
            .order_by('-same_category', '-shared_tags', '-created_on', '-pk')
        )
        context['related_posts'] = list(related_qs[:4])
        return context

class CategoryView(generic.ListView):
    model = Post
    paginate_by = 12
    template_name = 'index.html'

    def get_queryset(self):
        self.category_slug = self.kwargs.get('category')
        return Post.objects.filter(status=1, category=self.category_slug).order_by('-is_featured', '-created_on')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        category_dict = dict(Post.CATEGORY_CHOICES)
        category_label = category_dict.get(self.category_slug, self.category_slug.replace('-', ' ').title())
        context['archive_type'] = 'Category'
        context['archive_title'] = category_label
        context['writer'] = get_writer()
        return context


class TagView(generic.ListView):
    model = Post
    paginate_by = 12
    template_name = 'index.html'

    def get_queryset(self):
        self.tag_slug = self.kwargs.get('slug')
        return Post.objects.filter(status=1, tags__slug=self.tag_slug).distinct().order_by('-is_featured', '-created_on')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tag = Tag.objects.filter(slug=self.tag_slug).first()
        context['archive_type'] = 'Tag'
        context['archive_title'] = f"#{tag.name}" if tag else f"#{self.tag_slug}"
        context['writer'] = get_writer()
        return context


class SearchView(generic.ListView):
    paginate_by = 15
    template_name = 'search.html'

    def get_queryset(self):
        form = SearchForm(self.request.GET)
        raw_q = self.request.GET.get('q', '').strip()
        if form.is_valid():
            self.query = form.cleaned_data.get('q', '').strip()
        else:
            self.query = raw_q

        if self.query:
            q_filter = (
                Q(title__icontains=self.query) |
                Q(category__icontains=self.query) |
                Q(tags__name__icontains=self.query) |
                Q(intro__icontains=self.query) |
                Q(recipe__icontains=self.query)
            )
            object_list = (
                Post.objects.filter(status=1)
                .filter(q_filter)
                .annotate(
                    priority=Min(
                        Case(
                            When(title__icontains=self.query, then=Value(1)),
                            When(tags__name__icontains=self.query, then=Value(2)),
                            When(category__icontains=self.query, then=Value(3)),
                            default=Value(4),
                            output_field=IntegerField()
                        )
                    )
                )
                .distinct()
                .order_by('priority', '-is_featured', '-views', '-created_on')
            )
        else:
            object_list = Post.objects.filter(status=1).order_by('-is_featured', '-views', '-created_on')
        return object_list.select_related('author')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['query'] = getattr(self, 'query', '')
        context['writer'] = get_writer()
        if not context['object_list']:
            context['popular_posts'] = (
                Post.objects.filter(status=1)
                .select_related('author')
                .order_by('-is_featured', '-views', '-created_on')[:6]
            )
        return context


def home(request):
    if 'page' in request.GET and request.GET['page'] == '1':
        return redirect('home')  # Redirect to the home page without the ?page=1 parameter

    # If user explicitly navigated to full site via logo or main site button:
    if request.GET.get('full_site') == '1':
        request.session['viewing_full_site'] = True
        return PostList.as_view()(request)

    # Fresh click from Instagram bio/post:
    user_agent = request.META.get('HTTP_USER_AGENT', '')
    referer = request.META.get('HTTP_REFERER', '')
    if 'fbclid' in request.GET or 'instagram.com' in referer:
        request.session['viewing_full_site'] = False
        return redirect('linkinbio')

    # If they are browsing around the full site:
    if request.session.get('viewing_full_site'):
        return PostList.as_view()(request)

    # Initial tap in-app without referer/fbclid:
    if 'Instagram' in user_agent:
        return redirect('linkinbio')

    return PostList.as_view()(request)


def linkinbio(request):
    """
    Instagram landing page:
    Shows all published recipes that have an image, ordered newest to oldest.
    """
    # 1. Check if there are posts with instagram_posted_at set
    posts = Post.objects.filter(
        status=1,
        instagram_posted_at__isnull=False
    ).exclude(image="").order_by("-instagram_posted_at")

    # 2. If the queue was reset (no instagram_posted_at timestamps),
    # display all published posts by creation date so the grid is fully populated
    if not posts.exists():
        posts = Post.objects.filter(
            status=1
        ).exclude(image="").order_by("-created_on")

    return render(request, "linkinbio.html", {"posts": posts})

def search_autocomplete(request):
    query = request.GET.get('q', '').strip()
    if query:
        q_filter = (
            Q(title__icontains=query) |
            Q(category__icontains=query) |
            Q(tags__name__icontains=query) |
            Q(intro__icontains=query) |
            Q(recipe__icontains=query)
        )
        base_qs = (
            Post.objects.filter(status=1)
            .filter(q_filter)
            .annotate(
                priority=Min(
                    Case(
                        When(title__icontains=query, then=Value(1)),
                        When(tags__name__icontains=query, then=Value(2)),
                        When(category__icontains=query, then=Value(3)),
                        default=Value(4),
                        output_field=IntegerField()
                    )
                )
            )
            .distinct()
            .order_by('priority', '-is_featured', '-views', '-created_on')
        )
        total_count = base_qs.count()
        posts = base_qs[:12]
        results = [
            {
                'title': post.title,
                'url': post.get_absolute_url(),
                'image_url': post.image.url if post.image else '',
                'category_label': post.get_category_display() if post.category else '',
            }
            for post in posts
        ]
        return JsonResponse({
            'results': results,
            'query': query,
            'total_count': total_count,
        })
    else:
        # When q is empty, return top 6 popular recipes + top populated tag slugs
        popular_posts = (
            Post.objects.filter(status=1)
            .order_by('-is_featured', '-views', '-created_on')[:6]
        )
        results = [
            {
                'title': post.title,
                'url': post.get_absolute_url(),
                'image_url': post.image.url if post.image else '',
                'category_label': post.get_category_display() if post.category else '',
            }
            for post in popular_posts
        ]
        db_tags = list(
            Tag.objects.annotate(num_posts=Count('posts'))
            .filter(num_posts__gt=0)
            .order_by('-num_posts')
            .values_list('slug', flat=True)[:5]
        )
        default_tags = ['sourdough', 'armenian', 'cookies', 'bbq', 'matcha']
        suggested_tags = []
        for t in db_tags + default_tags:
            if t not in suggested_tags:
                suggested_tags.append(t)
            if len(suggested_tags) >= 5:
                break

        return JsonResponse({
            'results': results,
            'suggested_tags': suggested_tags,
            'is_popular': True,
        })


def rate_post(request, slug):
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    qs = Post.objects.all() if request.user.is_staff else Post.objects.filter(status=1)
    post = get_object_or_404(qs, slug=slug)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    rating = payload.get('rating')
    if type(rating) is not int or not (1 <= rating <= 5):
        return JsonResponse({'error': 'Rating must be an integer between 1 and 5.'}, status=400)

    ip_hash = get_client_ip_hash(request)
    if is_rating_throttled(ip_hash):
        return JsonResponse({'error': 'Too many rating requests. Please try again later.'}, status=429)

    record_post_rating(post, ip_hash, rating)
    return JsonResponse({
        'average': post.average_rating,
        'count': post.rating_count,
    })


def author_detail(request, author_slug):
    slug_key = author_slug.lower()
    if slug_key in LEGACY_AUTHOR_REDIRECTS:
        return redirect(
            'author_detail',
            author_slug=LEGACY_AUTHOR_REDIRECTS[slug_key],
            permanent=True,
        )

    profile = AUTHOR_PROFILES.get(slug_key)
    if not profile:
        raise Http404("Author not found.")

    User = get_user_model()
    writer = get_writer()

    if slug_key == 'nicole':
        author_user = (
            User.objects.filter(username__iexact=writer).first()
            or User.objects.filter(username__iexact='nicole').first()
            or User.objects.filter(username__iexact='kitty').first()
        )
    elif slug_key == 'andy':
        author_user = (
            User.objects.filter(username__iexact='andy').first()
            or User.objects.filter(username__iexact='lobot').first()
        )
    else:
        author_user = User.objects.filter(username__iexact=slug_key).first()

    if not author_user:
        raise Http404("Author not found.")

    posts_qs = (
        Post.objects.filter(status=1, author=author_user)
        .select_related('author')
        .order_by('-created_on')
    )
    recipe_count = posts_qs.count()
    paginator = Paginator(posts_qs, PostList.paginate_by)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'author_detail.html',
        {
            'author_name': profile['name'],
            'author_slug': profile['slug'],
            'author_bio': profile['bio'],
            'other_author_name': profile['other_author_name'],
            'other_author_slug': profile['other_author_slug'],
            'recipe_count': recipe_count,
            'page_obj': page_obj,
            'posts': page_obj.object_list,
            'paginator': paginator,
            'is_paginated': page_obj.has_other_pages(),
            'writer': writer,
        },
    )


post_detail = PostDetail.as_view()
category_detail = CategoryView.as_view()
tag_detail = TagView.as_view()



from django.views import generic
from .models import Post, PostImage
from django.shortcuts import redirect, render
from django.http import JsonResponse
from environs import Env

from django import forms

env = Env()
# env.read_env()

class SearchForm(forms.Form):
    q = forms.CharField(widget=forms.TextInput(attrs={'class': 'form-control me-2', 'placeholder': 'find a recipe! 😋'}), required=True,)

# Create your views here.
    
class PostList(generic.ListView):
    queryset = Post.objects.filter(status=1).order_by('-created_on')
    paginate_by = 8
    template_name = 'index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['writer'] = env.str('DB_USER')  # Set the value of the variable
        return context

class PostDetail(generic.DetailView):
    model = Post
    template_name = 'post_detail.html'
    
    def get_context_data(self, **kwargs):
        # Call the base implementation first to get a context
        context = super().get_context_data(**kwargs)
        # Add in a QuerySet of all the books
        # context['image_list'] = PostImage.objects.all()
        # context['image_list'] = self.get_object().postimage_set.all()

        context['image_list'] = PostImage.objects.filter(post__slug=self.kwargs.get('slug'))
        context['writer'] = env.str('DB_USER')  # Set the value of the variable
        return context

class SearchView(generic.ListView):
    paginate_by = 15
    template_name = 'search.html'

    def get_queryset(self):
        form = SearchForm(self.request.GET)
        # object_list = Post.objects.filter(status=1)
        # object_list = []

        if form.is_valid():
            self.query = form.cleaned_data.get('q', '').strip()
            object_list = Post.objects.filter(status=1, title__search=self.query)
        else:
            # object_list = []
            object_list = Post.objects.filter(status=1)
        return object_list

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['query'] = self.query if hasattr(self, 'query') else ''
        # context['search_form'] = SearchForm(self.request.GET)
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
        # Fetch up to 5 matching published posts
        posts = Post.objects.filter(status=1, title__icontains=query).order_by('-created_on')[:5]
        results = [
            {
                'title': post.title,
                'url': post.get_absolute_url()
            }
            for post in posts
        ]
    else:
        results = []
    
    return JsonResponse({'results': results})

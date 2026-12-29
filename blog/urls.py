from .views import (
    PostList,
    PostDetail,
    SearchView,
    CategoryView,
    TagView,
    author_detail,
    home,
    search_autocomplete,
    linkinbio,
    rate_post,
)
from django.urls import path

from django.views.generic import TemplateView

urlpatterns = [
    path('about/', TemplateView.as_view(template_name = 'about.html'), name = 'about'),
    path('sentient-donut/', TemplateView.as_view(template_name = 'sentient_donut.html'), name = 'sentient_donut'),
    path('disclaimer/', TemplateView.as_view(template_name = 'disclaimer.html'), name = 'disclaimer'),
    path('privacy/', TemplateView.as_view(template_name = 'privacy.html'), name = 'privacy'),
    path('search/', SearchView.as_view(), name = 'search'),
    path('search/autocomplete/', search_autocomplete, name='search_autocomplete'),
    path('category/<slug:category>/', CategoryView.as_view(), name='category_detail'),
    path('tag/<slug:slug>/', TagView.as_view(), name='tag_detail'),
    path('author/<slug:author_slug>/', author_detail, name='author_detail'),
    path('linkinbio/', linkinbio, name = 'linkinbio'),
    path('<slug:slug>/rate/', rate_post, name='rate_post'),
    path('<slug:slug>/', PostDetail.as_view(), name = 'post_detail'),
    path('', home, name = 'home'),
]

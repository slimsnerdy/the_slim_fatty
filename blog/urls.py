from .views import PostList, PostDetail, SearchView, home, search_autocomplete, linkinbio
from django.urls import path

from django.views.generic import TemplateView

urlpatterns = [
    path('about/', TemplateView.as_view(template_name = 'about.html'), name = 'about'),
    path('disclaimer/', TemplateView.as_view(template_name = 'disclaimer.html'), name = 'disclaimer'),
    path('privacy/', TemplateView.as_view(template_name = 'privacy.html'), name = 'privacy'),
    path('search/', SearchView.as_view(), name = 'search'),
    path('search/autocomplete/', search_autocomplete, name='search_autocomplete'),
    path('linkinbio/', linkinbio, name = 'linkinbio'),
    path('<slug:slug>/', PostDetail.as_view(), name = 'post_detail'),
    path('', home, name = 'home'),
]
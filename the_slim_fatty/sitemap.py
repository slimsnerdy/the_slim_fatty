from django.contrib.sitemaps import Sitemap
from blog.models import Post

from django.contrib import sitemaps
from django.urls import reverse

class BlogPostsSitemap(Sitemap):
    priority = 0.6
    # changefreq = 'hourly'
    
    def items(self):
        # return Post.objects.all()
        return Post.objects.filter(status=1)  #NO DRAFTS INCLUDED

    # def lastmod(self, obj):
    #     return obj.updated_at


class StaticViewSitemap(sitemaps.Sitemap):
    # priority = 0.7
    # changefreq = 'daily'

    def items(self):
        return ['home', 'contact', 'about', 'sentient_donut', 'disclaimer', 'privacy']

    def location(self, item):
        return reverse(item)
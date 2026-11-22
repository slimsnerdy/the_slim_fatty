from django.contrib import admin
from .models import Post, PostImage, Tag
from django.utils.html import format_html


# Register your models here.

@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}


class PostImageInline(admin.StackedInline):
    model = PostImage
    readonly_fields = ('image_preview',)

# 👑 THE DJANGO 6 FIX: Move obj.image.url out into format_html's argument array [6-30-26]
    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 64px; height: 64px; object-fit: cover;" />', obj.image.url)
        return ""


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug', 'category', 'is_featured', 'status', 'views', 'created_on', 'image_preview')
    list_editable = ('category', 'is_featured')
    list_filter = ('status', 'category', 'is_featured')
    search_fields = ['title']
    prepopulated_fields = {'slug': ('title',)}
    autocomplete_fields = ('tags',)
    inlines = [PostImageInline]
    readonly_fields = ('views', 'image_preview')
    
    # 🎨 Force the custom roomy "Landy" layout from the static/admin/css path
    class Media:    # 7-2-26
        css = {
            'all': ('admin/css/custom_prose.css',)
        }

    class Meta:
        model = Post

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 64px; height: 64px; object-fit: cover;" />', obj.image.url)
        return ""


@admin.register(PostImage)
class PostImageAdmin(admin.ModelAdmin):
    list_display = ('get_title', 'image_preview', )
    readonly_fields = ('image_preview',)

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 64px; height: 64px; object-fit: cover;" />', obj.image.url)
        return ""

    @admin.display(description='Title', ordering='post__title')
    # @admin.display(ordering='book__author', description='Author')
    def get_title(self, obj):
        return obj.post.title
# https://stackoverflow.com/a/164631/1064843
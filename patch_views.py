import sys

with open('blog/views.py', 'r') as f:
    content = f.read()

import_target = "from django.shortcuts import redirect"
import_replacement = "from django.shortcuts import redirect\nfrom django.http import JsonResponse"

if import_target in content and "from django.http import JsonResponse" not in content:
    content = content.replace(import_target, import_replacement)

new_view = """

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
"""
if "def search_autocomplete" not in content:
    content += new_view

with open('blog/views.py', 'w') as f:
    f.write(content)
print("views.py patched")

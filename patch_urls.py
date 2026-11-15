import sys

with open('blog/urls.py', 'r') as f:
    content = f.read()

import_target = "from .views import PostList, PostDetail, SearchView, home"
import_replacement = "from .views import PostList, PostDetail, SearchView, home, search_autocomplete"

if import_target in content:
    content = content.replace(import_target, import_replacement)

path_target = "path('search/', SearchView.as_view(), name = 'search'),"
path_replacement = "path('search/', SearchView.as_view(), name = 'search'),\n    path('search/autocomplete/', search_autocomplete, name='search_autocomplete'),"

if path_target in content and "search_autocomplete" not in content.split("urlpatterns = [")[1]:
    content = content.replace(path_target, path_replacement)

with open('blog/urls.py', 'w') as f:
    f.write(content)
print("urls.py patched")

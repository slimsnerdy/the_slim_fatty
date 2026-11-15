import os
import django
from django.test.client import RequestFactory
from environs import Env

env = Env()
env.read_env()

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "the_slim_fatty.settings")
django.setup()

from django.contrib.admin.sites import site
from accounts.models import CustomUser

request = RequestFactory().get('/admin/accounts/customuser/add/')
request.user = CustomUser(is_superuser=True, is_staff=True)

admin_instance = site._registry[CustomUser]
try:
    response = admin_instance.add_view(request)
    print("Add view rendered successfully!")
except Exception as e:
    import traceback
    traceback.print_exc()


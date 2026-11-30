"""Django admin (http://localhost:8000/admin/) - every model is registered for emergency data fixes."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.apps import apps

from . import models

admin.site.register(models.User, UserAdmin)
for m in apps.get_app_config("erp").get_models():
    if m is not models.User:
        admin.site.register(m)

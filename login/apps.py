from django.apps import AppConfig
from django.contrib import admin


class LoginConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'login'

    def ready(self):
        import login.signals  # noqa: F401

        admin.site.site_header = 'DART Administration'
        admin.site.site_title = 'DART Admin'
        admin.site.index_title = 'Manage users, documents & tasks'
        admin.site.site_url = '/'
        admin.site.enable_nav_sidebar = True

"""Local checks using Django's temporary test database and synthetic accounts."""
import io
import secrets
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.urls import reverse

from .admin import CustomUserCreationForm


class ReviewTests(TestCase):
    def test_health_and_login(self):
        self.assertEqual(self.client.get('/healthz').content, b'ok')
        self.assertEqual(self.client.get('/login/').status_code, 200)

    def test_document_list_requires_sign_in(self):
        self.assertRedirects(self.client.get('/'), '/login/?next=/')

    def test_admin_bootstrap_requires_secret(self):
        with patch.dict('os.environ', {'ADMIN_PASSWORD': ''}):
            with self.assertRaises(CommandError):
                call_command('create_default_admin')
        self.assertFalse(User.objects.exists())

    def test_admin_password_is_not_logged_or_reset_on_restart(self):
        out = io.StringIO()
        password = secrets.token_urlsafe(32)
        with patch.dict('os.environ', {'ADMIN_PASSWORD': password}):
            call_command('create_default_admin', stdout=out)
        with patch.dict('os.environ', {'ADMIN_PASSWORD': secrets.token_urlsafe(32)}):
            call_command('create_default_admin', stdout=out)
        self.assertNotIn(password, out.getvalue())
        user = User.objects.get()
        self.assertTrue(user.check_password(password))
        self.client.force_login(user)
        for name in ('incoming', 'outgoing', 'profile', 'tasks', 'createrec'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_admin_form_requires_explicit_password(self):
        form = CustomUserCreationForm(data={
            'username': 'review', 'department': 'Demo', 'role': 'Reviewer',
            'email': 'review@example.com', 'birth_date': '2000-01-01',
        })
        self.assertIn('password1', form.errors)

    def test_import_does_not_assign_predictable_passwords(self):
        importer = admin.site._registry[User]
        rows = 'username,email,department,role\nreview,review@example.com,Demo,Reviewer\n'
        self.assertEqual(importer._import_users_csv(io.StringIO(rows)), (1, 0, []))
        self.assertFalse(User.objects.get().has_usable_password())
        user = User.objects.get()
        user.set_password(secrets.token_urlsafe(32))
        user.save()
        self.assertEqual(importer._import_users_csv(io.StringIO(rows)), (0, 1, []))
        self.assertEqual(User.objects.get().password, user.password)

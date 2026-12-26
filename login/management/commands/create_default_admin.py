"""
Management command to create a default admin user if no users exist.
This is useful for initial setup, especially on Render where shell access is limited.
"""
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from login.models import Profile
import os


class Command(BaseCommand):
    help = 'Creates a default admin user if no users exist'

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            type=str,
            default='admin',
            help='Username for the default admin (default: admin)'
        )
        parser.add_argument(
            '--email',
            type=str,
            default='admin@example.com',
            help='Email for the default admin (default: admin@example.com)'
        )

    @transaction.atomic
    def handle(self, *args, **options):
        # Check if any users exist
        if User.objects.exists():
            self.stdout.write(
                self.style.WARNING('Users already exist. Skipping default admin creation.')
            )
            return

        password = os.environ.get('ADMIN_PASSWORD')
        if not password:
            raise CommandError('Set ADMIN_PASSWORD before first startup.')
        validate_password(password, User(username=options['username'], email=options['email']))
        username = options['username']
        email = options['email']

        # Create superuser
        try:
            user = User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
                first_name='Admin',
                last_name='User'
            )
            
            Profile.objects.update_or_create(
                user=user, defaults={'department': 'Administrators', 'role': 'Administrator'}
            )
            self.stdout.write(self.style.SUCCESS('Admin created. Change the password on first login.'))
        except Exception as e:
            raise CommandError('Could not initialize the admin account.') from e

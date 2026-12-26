"""Allow sign-in by username or unambiguous email."""
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User

class EmailOrUsernameModelBackend(ModelBackend):
    """Authenticate with username or email (case-insensitive)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if not username or password is None:
            return None

        user = None
        try:
            user = User.objects.get(username__iexact=username)
        except User.DoesNotExist:
            email_matches = User.objects.filter(email__iexact=username).order_by('id')
            if email_matches.count() == 1:
                user = email_matches.first()
            elif email_matches.count() > 1:
                # Ambiguous email — do not authenticate
                User().set_password(password)
                return None
            else:
                User().set_password(password)
                return None
        except User.MultipleObjectsReturned:
            user = User.objects.filter(username__iexact=username).order_by('id').first()

        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

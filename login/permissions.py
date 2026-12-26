"""Document access helpers."""
from django.urls import reverse

from .models import DocumentRecipient


def user_can_access_document(user, document):
    """
    True if the user may view the document (lists/files/modal).

    Creators always can. Recipients can when:
    - Parallel / Collaborative: any assignee row exists
    - Sequential: they have received (or closed) their step, or they are
      the current next-in-line (same gate as Incoming)
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if document.created_by_id == user.id:
        return True

    link = DocumentRecipient.objects.filter(document=document, user=user).first()
    if not link:
        return False

    if document.workflow_type == 'SEQUENTIAL':
        if link.is_received or link.status == 'CLOSED':
            return True
        # Unreceived: only the active next recipient (matches Incoming)
        return link.can_act()

    return True


def user_can_mutate_document(user, document):
    """
    True if the user may add actions, replace files, or forward.

    Creators always can (while the document is open). Recipients must have
    received the document; sequential recipients must also be able to act.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(document, 'status', None) == 'CLOSED':
        return False

    if document.created_by_id == user.id:
        return True

    link = DocumentRecipient.objects.filter(document=document, user=user).first()
    if not link or link.status == 'CLOSED':
        return False
    if not link.is_received:
        return False
    if document.workflow_type == 'SEQUENTIAL':
        return link.can_act()
    return True


def document_file_path(document, download=False):
    """Same-origin path for authenticated file access (never a permanent S3 URL)."""
    if not document or not document.file:
        return '#'
    url = reverse('serve_document_file', kwargs={'document_id': document.id})
    if download:
        return f'{url}?download=1'
    return url


def profile_avatar_path(user):
    """Same-origin path for a user's profile image."""
    if not user:
        return '#'
    return reverse('serve_profile_avatar', kwargs={'user_id': user.id})

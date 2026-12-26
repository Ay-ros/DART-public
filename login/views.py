from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.models import User
from django.contrib.auth.views import PasswordResetConfirmView
from django.conf import settings
from .forms import OutgoingDocumentForm, ProfileForm, CustomPasswordChangeForm
from .models import Document, Profile, Notification, DocumentAction, DocumentRecipient, Task, TaskAssignment
from django.db.models import Q
from datetime import datetime, timedelta
import uuid
from django.http import JsonResponse, FileResponse, Http404, HttpResponseForbidden, HttpResponse
from django.db import transaction
from django.utils.html import format_html
from django.urls import reverse, reverse_lazy
from django.db import models
from django.utils import timezone
from django.core.files.base import ContentFile
import logging
import json
import os
import mimetypes
import base64
import re
from urllib.parse import quote

from .pdf_signature import (
    embed_signature_in_pdf_bytes,
    normalize_signature_png,
    pdf_page_count,
    render_pdf_page_png,
    MAX_SIGNATURE_UPLOAD_BYTES,
    DEFAULT_WIDTH_NORM,
)

class DartPasswordResetConfirmView(PasswordResetConfirmView):
    """Clear the password reminder after a successful email reset."""

    template_name = 'registration/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

    def form_valid(self, form):
        response = super().form_valid(form)
        user = getattr(self, 'user', None)
        profile = getattr(user, 'profile', None) if user else None
        if profile is not None and profile.must_change_password:
            profile.must_change_password = False
            profile.save(update_fields=['must_change_password'])
        return response


@login_required
def send_password_reset_email_view(request):
    """Send a password-reset link to the signed-in user's email (verification required)."""
    if request.method != 'POST':
        return redirect('profile')

    email = (request.user.email or '').strip()
    if not email:
        messages.error(
            request,
            'Your account has no email address. Ask an admin to add one before resetting your password.',
        )
        return redirect('profile')

    form = PasswordResetForm({'email': email})
    if form.is_valid():
        form.save(
            request=request,
            use_https=request.is_secure(),
            from_email=settings.DEFAULT_FROM_EMAIL,
            email_template_name='registration/password_reset_email.txt',
            subject_template_name='registration/password_reset_subject.txt',
        )
        messages.success(
            request,
            f'We sent a password reset link to {email}. Open it to choose a new password.',
        )
    else:
        messages.error(request, 'Could not send a reset email. Check that your email address is valid.')
    return redirect('profile')

from .pdf_qr import embed_qr_in_pdf_bytes, normalize_placement, QR_PLACEMENT_CHOICES
from .permissions import user_can_access_document, user_can_mutate_document, document_file_path, profile_avatar_path

# Helper function to determine document notification route
def get_document_notification_link(document, user):
    """
    Determine the correct route for a document notification based on user's relationship to the document.
    Returns: URL path to the appropriate page (incoming, mydoc, or outgoing)
    """
    # Check if user is the creator
    if document.created_by == user:
        # Creator should see it in mydoc (received) or outgoing (created)
        # Check if user has received it (as recipient)
        recipient_link = DocumentRecipient.objects.filter(
            document=document,
            user=user,
            is_received=True
        ).first()
        if recipient_link:
            return '/mydoc/'
        else:
            return '/outgoing/'

    # Check if user is a recipient
    recipient_link = DocumentRecipient.objects.filter(
        document=document,
        user=user
    ).first()

    if recipient_link:
        if recipient_link.is_received:
            # User has received it, show in mydoc
            return '/mydoc/'
        else:
            # User hasn't received it yet, show in incoming
            return '/incoming/'

    # Default fallback
    return '/incoming/'

# Department abbreviation mapping
# Includes variations to handle different formats in database
DEPARTMENT_ABBREVIATIONS = {
    # BSBA variations
    'Bachelor of Science in Business Administration (BSBA)': 'BSBA',
    'Bachelor of Science in Business Administration': 'BSBA',
    'BSBA': 'BSBA',
    # BTVTED variations
    'Bachelor of Technical - Vocational Teacher Education (BTVTED)': 'BTVTED',
    'Bachelor of Technical - Vocational Teacher Education': 'BTVTED',
    'BTVTED': 'BTVTED',
    # BSC variations
    'Bachelor of Science in Criminology (BSC)': 'BSC',
    'Bachelor of Science in Criminology': 'BSC',
    'Bachelor of Science in Criminology - Dean': 'BSC',
    'BSC': 'BSC',
    # BSIT variations
    'Bachelor of Science in Information Technology (BSIT)': 'BSIT',
    'Bachelor of Science in Information Technology': 'BSIT',
    'BSIT': 'BSIT',
    # Admin variations
    'Administrators (ADMIN)': 'ADMIN',
    'Administrators': 'ADMIN',
    'ADMIN': 'ADMIN',
    # VP variations
    'Vice-President (VP)': 'VP',
    'Vice-President': 'VP',
    'VP': 'VP',
}

# Document type abbreviation mapping (for tracking numbers)
# Maps database codes to SHORT tracking number codes
DOCUMENT_TYPE_ABBREVIATIONS = {
    'MEMO': 'MEMO',
    'OFFICIAL_LETTER': 'OFFLTR',
    'ENDORSEMENT_LETTER': 'ENDLTR',
    'NOTICE': 'NOTICE',
    'MINUTES': 'MINUTES',
    'RESOLUTION': 'RESO',
    'ADMIN_ORDER': 'ADMORD',
    'ADVISORY': 'ADVSY',
    'SYLLABUS': 'SYLB',
    'MODULE': 'MOD',
    'LESSON_PLAN': 'LP',
    'CURRICULUM_GUIDE': 'CURG',
    'STUDENT_HANDBOOK': 'STHB',
    'FACULTY_MANUAL': 'FACMAN',
    'ACADEMIC_CALENDAR': 'ACAL',
    'CLASS_RECORD': 'CLSREC',
    'APPOINTMENT_LETTER': 'APPTLTR',
    'LEAVE_APPLICATION': 'LEAVE',
    'TRAVEL_ORDER': 'TO',
    'TRAINING_CERTIFICATE': 'TRNCERT',
    'ATTENDANCE_REPORT': 'ATTRPT',
    'PAYROLL_SHEET': 'PAYROLL',
    'PURCHASE_REQUEST': 'PR',
    'PURCHASE_ORDER': 'PO',
    'RFQ': 'RFQ',
    'VOUCHER': 'VOUCH',
    'RECEIPT': 'RCPT',
    'BUDGET_PROPOSAL': 'BUDPROP',
    'LIQUIDATION_REPORT': 'LIQRPT',
    'INVENTORY_REPORT': 'INVRPT',
    'MOA': 'MOA',
    'MOU': 'MOU',
    'CONTRACT_SERVICE': 'COS',
    'NDA': 'NDA',
    'CONSENT_FORM': 'CONSENT',
    'INCIDENT_REPORT': 'INCRPT',
    'DISCIPLINARY_FORM': 'DISC',
    'AFFIDAVIT': 'AFFDVT',
    'PERMIT': 'PERMIT',
    'STRATEGIC_PLAN': 'STRATPLAN',
    'OPERATIONAL_PLAN': 'OPPLAN',
    'ANNUAL_REPORT': 'ANNRPT',
    'SAR': 'SAR',
    'QA_REPORT': 'QARPT',
    'PROJECT_PROPOSAL': 'PROJPROP',
    'MONITORING_EVAL': 'MONEVAL',
}

def logout_view(request):
    logout(request)
    list(messages.get_messages(request))  # Clear all messages
    messages.success(request, 'You have been successfully logged out.')
    return redirect('login')

def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        try:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                login(request, user)
                # Ensure user has a profile (create if missing)
                if not hasattr(user, 'profile'):
                    Profile.objects.get_or_create(user=user)
                return redirect('incoming')  # Redirect to incoming page after successful login
            else:
                messages.error(request, 'Invalid username/email or password')
        except Exception as e:
            # Log the error for debugging
            import logging
            logger = logging.getLogger(__name__)
            logger.error('DART operation failed in login_view.')
            messages.error(request, f'An error occurred during login. Please try again.')
            if settings.DEBUG:
                messages.error(request, f'Error details: {str(e)}')

    return render(request, 'login.html')

@login_required
def index_view(request):
    # Show documents where the current user is a recipient (incoming docs)
    recipient_links = DocumentRecipient.objects.filter(
        user=request.user
    ).select_related('document').order_by('-document__created_at')

    documents = [link.document for link in recipient_links]

    return render(request, 'incoming.html', {
        'documents': documents,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None
    })

@login_required
def outgoing_view(request):
    # Show documents where the current user is the sender (outgoing docs) or has forwarded them
    documents = Document.objects.filter(
        # Show documents created by user (that are outgoing)
        # OR documents that the user has forwarded (regardless of original type)
        Q(created_by=request.user, is_incoming=False) |
        Q(recipients__forwarded_by=request.user)
    ).prefetch_related(
        'recipients',
        'recipients__user'
    ).order_by('-created_at').distinct()

    # For each document, get its workflow status (same rules as Incoming / get_current_recipient)
    for doc in documents:
        doc_recipients = doc.recipients.all()

        if doc.workflow_type == 'SEQUENTIAL':
            current_link = doc.get_current_recipient()
            next_link = None
            if current_link:
                next_link = doc.recipients.filter(
                    sequence__gt=current_link.sequence,
                    status='PENDING',
                    is_received=False,
                ).order_by('sequence').first()
            doc.current_recipient = current_link.user if current_link else None
            doc.next_recipient = next_link.user if next_link else None
        elif doc.workflow_type == 'COLLABORATIVE':
            # Reviewers who have received and not yet closed
            active_recipients = doc_recipients.filter(
                is_received=True,
                status='PENDING',
            ).exclude(user=doc.created_by)
            doc.active_recipients = [r.user for r in active_recipients]
        else:  # PARALLEL
            # Assignees currently working it (received, not closed)
            active_recipients = doc_recipients.filter(
                is_received=True,
                status='PENDING',
            )
            waiting_recipients = doc_recipients.filter(
                is_received=False,
                status='PENDING',
            )
            doc.active_recipients = [r.user for r in active_recipients]
            doc.waiting_recipients = [r.user for r in waiting_recipients]

    return render(request, 'outgoing.html', {
        'documents': documents,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None
    })

@login_required
def mydoc_view(request, document_id=None):
    # Show only received documents for the current user that are not closed
    base_query = DocumentRecipient.objects.filter(
        user=request.user,
        is_received=True  # Only show received documents
    ).exclude(
        status='CLOSED'  # Exclude documents that this recipient has closed
    ).exclude(
        document__status__in=['CLOSED', 'COMPLETED']  # Terminal document states
    ).select_related('document')

    # If a specific document_id is provided (from notification click)
    specific_document = None
    if document_id:
        try:
            # Get the specific document
            specific_document = Document.objects.get(id=document_id)

            # Check if the user has access to this document (creator or eligible recipient)
            if not user_can_access_document(request.user, specific_document):
                specific_document = None
            else:
                # Prefer opening from this user's received link when present
                user_has_access = DocumentRecipient.objects.filter(
                    document=specific_document,
                    user=request.user,
                    is_received=True,
                ).exists()
                if not user_has_access and specific_document.created_by_id != request.user.id:
                    # Assigned but not yet received — send them to Incoming instead of My Docs
                    specific_document = None
                    return redirect('incoming')
                if not user_has_access:
                    specific_document = None
        except Document.DoesNotExist:
            # If document doesn't exist, ignore the document_id parameter
            specific_document = None

    # Filter documents based on workflow type
    filtered_links = []
    for link in base_query:
        if link.document.workflow_type == 'SEQUENTIAL':
            # For sequential workflow, verify this user is the current recipient
            current_recipient = link.document.get_current_recipient()
            # If there's no current recipient (all have received) or this user is the current recipient
            # or this user has already received the document (is_received=True)
            if not current_recipient or link.user == request.user:
                # Additional check: make sure this user is the current or a past recipient, not a future one
                if link.is_received == True:  # This user has already received the document
                    filtered_links.append(link)
        else:
            # For parallel and collaborative workflows, include all received documents
            filtered_links.append(link)

    documents = [r.document for r in filtered_links]
    users = User.objects.select_related('profile').exclude(id=request.user.id)

    context = {
        'documents': documents,
        'recipient_links': filtered_links,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'all_users': users
    }

    # If accessing from a notification, add the specific document to the context
    if specific_document:
        context['specific_document'] = specific_document

    return render(request, 'mydoc.html', context)

@login_required
def incoming_view(request):
    # Show only documents that are incoming (not yet received) and assigned to the current user
    # Get DocumentRecipient records for documents that:
    # 1. Are assigned to the current user
    # 2. Haven't been received yet (is_received=False)
    # 3. Are still pending
    # 4. The document itself is not closed
    base_query = DocumentRecipient.objects.filter(
        user=request.user,
        is_received=False,  # Only show documents that haven't been received yet
        status='PENDING'  # Only show pending documents
    ).select_related('document').filter(
        document__status__in=['PENDING', 'IN_PROGRESS']  # Only show documents that are still pending or in progress at document level
    )

    # For sequential workflow, only show documents where the user is the current recipient
    filtered_links = []
    for link in base_query:
        if link.document.workflow_type == 'SEQUENTIAL':
            # For sequential workflow, we need to check if anyone in the sequence
            # has already received but not closed the document
            active_recipient = DocumentRecipient.objects.filter(
                document=link.document,
                status='PENDING',
                is_received=True
            ).exists()

            if active_recipient:
                # Someone has already received but not closed, so no one else should see it
                continue

            # Find the next recipient in sequence who hasn't received the document
            # This is THE MOST IMPORTANT CHECK - only the FIRST person in line should see it
            recipients_in_sequence = link.document.recipients.filter(
                status='PENDING',
                is_received=False
            ).order_by('sequence')

            # Get the FIRST recipient who hasn't received the document yet (lowest sequence number)
            next_recipient = recipients_in_sequence.first()


            if next_recipient and next_recipient.user == request.user:
                filtered_links.append(link)

        elif link.document.workflow_type == 'COLLABORATIVE':
            # For collaborative, all recipients can receive the document
            # Check that the document is not closed and user hasn't received it yet
            already_received = DocumentRecipient.objects.filter(
                document=link.document,
                user=request.user,
                is_received=True  # Check if user has already received it
            ).exists()

            if not already_received and link.document.status != 'CLOSED':
                filtered_links.append(link)
        else:  # PARALLEL workflow
            # For parallel, include all pending incoming documents
            # Double check that no other recipient has received this document yet
            # and ensure the document is not closed
            already_received = DocumentRecipient.objects.filter(
                document=link.document,
                user=request.user,
                is_received=True  # Check if user has already received it
            ).exists()

            if (not already_received) and link.document.status != 'CLOSED':
                filtered_links.append(link)

    documents = [r.document for r in filtered_links]
    response = render(request, 'incoming.html', {
        'documents': documents,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'incoming_trackings': [d.tracking_number for d in documents],
    })

    # Add cache control headers to prevent caching
    response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'

    return response

@login_required
def createrec_view(request):
    # Get all documents created by the current user
    documents = Document.objects.filter(created_by=request.user).order_by('-created_at')

    # Get all users except the current user for recipient selection
    users = User.objects.select_related('profile').exclude(id=request.user.id)

    if request.method == 'POST':
        import logging
        logger = logging.getLogger(__name__)


        form = OutgoingDocumentForm(request.POST, request.FILES, request=request)
        if form.is_valid():
            try:
                # Create the document
                document = form.save(commit=False)

                # Store uploaded file temporarily (we'll rename it after generating tracking number)
                uploaded_file = None
                original_extension = ''
                if 'file' in form.cleaned_data and form.cleaned_data['file']:
                    uploaded_file = form.cleaned_data['file']
                    original_extension = os.path.splitext(uploaded_file.name)[1]  # Get file extension (e.g., .pdf)

                document.created_by = request.user
                document.is_incoming = request.POST.get('is_incoming') == 'true'
                document.forwarded_by = request.user

                # Generate tracking number in format: DEPT-DOCTYPE-YEAR-SEQUENCE
                # Example: BSBA-AttendanceReport-2526-000000

                # Get department abbreviation
                dept_abbrev = 'ADMIN'  # Default fallback
                if hasattr(request.user, 'profile') and request.user.profile.department:
                    dept_name = request.user.profile.department.strip()
                    dept_abbrev = DEPARTMENT_ABBREVIATIONS.get(dept_name, dept_name[:5].upper())

                # Get document type abbreviation
                doc_type_code = document.document_type
                if doc_type_code == 'OTHER' and form.cleaned_data.get('custom_document_type'):
                    # Use custom document type, convert to CamelCase for abbreviation
                    custom_type = form.cleaned_data['custom_document_type'].strip()
                    # Convert to CamelCase (remove spaces, capitalize words)
                    words = custom_type.split()
                    doc_type_abbrev = ''.join(word.capitalize() for word in words)
                else:
                    doc_type_abbrev = DOCUMENT_TYPE_ABBREVIATIONS.get(doc_type_code, doc_type_code)

                # Get school year in format "2526" (last 2 digits of start year + last 2 digits of end year)
                current_date = timezone.now()
                current_year = current_date.year
                current_month = current_date.month
                # Determine school year (if month is June or later, it's the start of the next school year)
                if current_month >= 6:
                    start_year = current_year
                    end_year = current_year + 1
                else:
                    start_year = current_year - 1
                    end_year = current_year

                # Format as "2526" (last 2 digits of each year)
                year_str = f"{str(start_year)[-2:]}{str(end_year)[-2:]}"

                # Generate tracking number prefix
                tracking_prefix = f"{dept_abbrev}-{doc_type_abbrev}-{year_str}"

                # Get the last document number for this prefix
                with transaction.atomic():
                    last_doc = Document.objects.select_for_update().filter(
                        tracking_number__startswith=tracking_prefix
                    ).order_by('-tracking_number').first()

                    if last_doc:
                        # Extract sequence number from tracking number
                        # Format: DEPT-DOCTYPE-YEAR-SEQUENCE
                        parts = last_doc.tracking_number.split('-')
                        if len(parts) >= 4:
                            try:
                                last_num = int(parts[-1])
                                new_num = last_num + 1
                            except ValueError:
                                new_num = 1
                        else:
                            new_num = 1
                    else:
                        new_num = 1

                    new_tracking_number = f"{tracking_prefix}-{new_num:06d}"

                    # Ensure uniqueness in a race condition
                    while Document.objects.filter(tracking_number=new_tracking_number).exists():
                        new_num += 1
                        new_tracking_number = f"{tracking_prefix}-{new_num:06d}"

                    document.tracking_number = new_tracking_number

                # Save custom document type if provided
                if form.cleaned_data.get('custom_document_type'):
                    document.custom_document_type = form.cleaned_data['custom_document_type']

                # Set created_at for incoming documents
                if document.is_incoming and form.cleaned_data.get('created_at'):
                    document.created_at = form.cleaned_data['created_at']
                else:
                    document.created_at = timezone.now()

                # Set deadline if provided
                if form.cleaned_data.get('deadline'):
                    document.deadline = form.cleaned_data['deadline']

                # Set origin based on document type
                if document.is_incoming:
                    origin_user = form.cleaned_data.get('origin_user')
                    if origin_user:
                        document.origin_user = origin_user  # Store the actual user reference
                        document.origin = origin_user.get_full_name()
                        if hasattr(origin_user, 'profile'):
                            # Format origin details in a cleaner way
                            department = origin_user.profile.department.strip()
                            role = origin_user.profile.role.strip()
                            if department and role:
                                document.origin += f"\n{department}\n{role}"
                            elif department:
                                document.origin += f"\n{department}"
                            elif role:
                                document.origin += f"\n{role}"
                        document.forwarded_by = request.user
                else:
                    if hasattr(request.user, 'profile'):
                        # Format origin details in a cleaner way
                        department = request.user.profile.department.strip()
                        role = request.user.profile.role.strip()
                        document.origin = request.user.get_full_name()
                        if department and role:
                            document.origin += f"\n{department}\n{role}"
                        elif department:
                            document.origin += f"\n{department}"
                        elif role:
                            document.origin += f"\n{role}"
                    else:
                        document.origin = request.user.username

                # Rename and attach file if uploaded
                if uploaded_file:
                    # Create new filename using tracking number + timestamp + original extension
                    from datetime import datetime
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    new_filename = f"{document.tracking_number}_{timestamp}{original_extension}"

                    # Read the file content
                    file_content = uploaded_file.read()

                    # Reset file pointer (in case it's needed later)
                    uploaded_file.seek(0)

                    embed_qr = request.POST.get('embed_qr') == '1'
                    qr_placement = normalize_placement(request.POST.get('qr_placement'))
                    if embed_qr and original_extension.lower() == '.pdf':
                        verify_url = request.build_absolute_uri(
                            reverse(
                                'qr_document_resolve',
                                kwargs={'tracking_number': document.tracking_number},
                            )
                        )
                        try:
                            file_content = embed_qr_in_pdf_bytes(file_content, verify_url, qr_placement)
                            document.qr_embedded = True
                            document.qr_placement = qr_placement
                        except Exception as qr_err:
                            logger.warning('DART operation failed in createrec_view.')

                    # Save the file with the new name
                    from django.core.files.base import ContentFile
                    document.file.save(new_filename, ContentFile(file_content), save=False)
                    document.file_name = new_filename


                try:
                    document.save()

                except Exception as save_error:
                    logger.error('DART operation failed in createrec_view.')
                    raise

                # Log file status after saving
                from django.conf import settings
                use_s3 = getattr(settings, 'USE_S3', False)
                if document.file:
                    file_key = document.file.name
                    if use_s3:

                        # Verify file was actually uploaded to S3
                        try:
                            # Use the same endpoint and credentials as the actual upload.
                            if not document.file.storage.exists(file_key):
                                raise FileNotFoundError(file_key)
                        except Exception as s3_verify_error:
                            logger.error('DART operation failed in createrec_view.')
                else:
                    logger.warning("Document saved but no file attached")

                # Handle recipients
                if document.is_incoming:
                    # Logging an incoming record means the paper is already in hand:
                    # auto-receive for the creator so it goes to My Documents / All Records
                    # (no redundant self-Receive step in Incoming).
                    DocumentRecipient.objects.create(
                        document=document,
                        user=request.user,
                        status='PENDING',
                        is_incoming=False,
                        is_received=True,
                        sequence=0
                    )
                    document.status = 'IN_PROGRESS'
                    document.save(update_fields=['status'])
                    DocumentAction.objects.create(
                        document=document,
                        action=f"Incoming document logged and received from {document.origin}",
                        performed_by=request.user
                    )
                else:
                    # For outgoing documents, add selected recipients
                    recipient_ids = form.cleaned_data.get('recipient_ids', [])

                    # Get the order of recipients from the form data
                    recipient_order = request.POST.getlist('recipient_order[]', [])
                    recipient_map = {str(r_id): idx for idx, r_id in enumerate(recipient_order)} if recipient_order else {}


                    for idx, recipient in enumerate(recipient_ids):
                        # Get sequence number - either from order map or fallback to form order
                        sequence = recipient_map.get(str(recipient.id), idx)

                        # For sequential workflow, only the first recipient should be active
                        is_incoming = True
                        is_received = False


                        # Create recipient link
                        DocumentRecipient.objects.create(
                            document=document,
                            user=recipient,
                            status='PENDING',
                            is_incoming=is_incoming,
                            is_received=is_received,
                            sequence=sequence
                        )

                        # Record the action
                        action_msg = f"Document assigned to {recipient.get_full_name() or recipient.username}"
                        if document.workflow_type == 'SEQUENTIAL':
                            action_msg += f" (Step {sequence + 1})"
                            if sequence == 0:
                                action_msg += " - Active (Current)"
                            else:
                                action_msg += " - Waiting (Not Yet Active)"
                        DocumentAction.objects.create(
                            document=document,
                            action=action_msg,
                            performed_by=request.user
                        )

                        # Create notification for new recipient
                        # Only notify the first recipient in sequential workflow, or all in parallel/collaborative
                        if document.workflow_type != 'SEQUENTIAL' or sequence == 0:
                            notification_link = get_document_notification_link(document, recipient)
                            Notification.objects.create(
                                user=recipient,
                                notification_type='document',
                                title='New Document Assigned',
                                message=f"You have been assigned a new document: {document.title}",
                                link=notification_link
                            )

                    # For collaborative workflow, also add the creator as a recipient
                    # This allows them to close the document from their mydoc view
                    if document.workflow_type == 'COLLABORATIVE':
                        DocumentRecipient.objects.create(
                            document=document,
                            user=request.user,  # The creator
                            status='PENDING',
                            is_incoming=False,  # Mark as outgoing for the creator
                            is_received=True,   # Already received by the creator
                            sequence=0,
                            forwarded_by=request.user
                        )

                        DocumentAction.objects.create(
                            document=document,
                            action="Creator added as document reviewer (can close collaborative workflow)",
                            performed_by=request.user
                        )

                messages.success(request, 'Document created successfully.')
                return redirect('createrec')
            except Exception as e:
                messages.error(request, f'Error creating document: {str(e)}')
    else:
        form = OutgoingDocumentForm(request=request)
        users_queryset = User.objects.select_related('profile').exclude(id=request.user.id)
        form.fields['recipient_ids'].queryset = users_queryset
        form.fields['origin_user'].queryset = users_queryset

    return render(request, 'createrec.html', {
        'documents': documents,
        'form': form,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'all_users': users,
        'qr_placement_choices': QR_PLACEMENT_CHOICES,
    })

@login_required
def allrec_view(request):
    user = request.user

    # Get filter parameters
    tracking_number = request.GET.get('tracking_number', '')
    title = request.GET.get('title', '')
    origin_user_id = request.GET.get('origin_user', '')
    document_type = request.GET.get('document_type', '')
    status = request.GET.get('status', '')
    created_by_id = request.GET.get('created_by', '')
    created_after = request.GET.get('created_after', '')
    created_before = request.GET.get('created_before', '')
    is_incoming = request.GET.get('is_incoming', '')

    # Start with a queryset instead of lists for better filtering
    outgoing_queryset = Document.objects.filter(created_by=user)

    # Get document IDs received by the user
    recipient_doc_ids = DocumentRecipient.objects.filter(
        user=user,
        is_incoming=False  # Only show documents that have been received
    ).values_list('document_id', flat=True)

    # Get all documents that the user has access to
    all_docs_queryset = Document.objects.filter(
        Q(id__in=recipient_doc_ids) | Q(created_by=user)
    ).select_related('origin_user', 'created_by', 'forwarded_by')

    # Filter by category (is_incoming)
    if is_incoming == 'True':
        docs_queryset = Document.objects.filter(id__in=recipient_doc_ids)
    elif is_incoming == 'False':
        docs_queryset = outgoing_queryset
    else:
        docs_queryset = all_docs_queryset

    # Apply filters using the ORM
    if tracking_number:
        docs_queryset = docs_queryset.filter(tracking_number__istartswith=tracking_number)

    if title:
        docs_queryset = docs_queryset.filter(title__icontains=title)

    if origin_user_id:
        docs_queryset = docs_queryset.filter(origin_user_id=origin_user_id)

    if document_type:
        docs_queryset = docs_queryset.filter(document_type=document_type)

    if status:
        docs_queryset = docs_queryset.filter(status=status)

    if created_by_id:
        docs_queryset = docs_queryset.filter(created_by_id=created_by_id)

    if created_after:
        created_after_date = datetime.strptime(created_after, '%Y-%m-%d')
        created_after_date = timezone.make_aware(created_after_date)
        docs_queryset = docs_queryset.filter(created_at__gte=created_after_date)

    if created_before:
        created_before_date = datetime.strptime(created_before, '%Y-%m-%d')
        created_before_date = timezone.make_aware(created_before_date)
        # Add one day to include the entire day
        created_before_date = created_before_date + timedelta(days=1)
        docs_queryset = docs_queryset.filter(created_at__lte=created_before_date)

    # Sort by created_at descending
    documents = docs_queryset.order_by('-created_at')

    # Get all users for the search dropdowns
    users = User.objects.select_related('profile').all()

    return render(request, 'allrec.html', {
        'documents': documents,
        'users': users,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'document_types': Document.DOCUMENT_TYPES,
        'selected_document_type': document_type,
    })

@login_required
def tasks_view(request):
    # Get tasks assigned to the current user
    # Custom ordering by dynamic priority for documents
    from django.db.models import Case, When, Value, IntegerField

    assigned_tasks = TaskAssignment.objects.filter(
        assigned_to=request.user,
        completed=False
    ).select_related('task').order_by('-task__priority', 'task__deadline')

    # Get all users for the assignment dropdown
    users = User.objects.select_related('profile').exclude(id=request.user.id)

    return render(request, 'tasks.html', {
        'assigned_tasks': assigned_tasks,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'users': users,
        'now': timezone.now()  # Pass current date for deadline comparison
    })

@login_required
def tasks2_view(request):
    # Show outgoing tasks page (tasks created by the current user)
    created_tasks = Task.objects.filter(
        created_by=request.user
    ).prefetch_related('assignments').order_by('-created_at')

    # Get all users for the assignment dropdown
    users = User.objects.select_related('profile').exclude(id=request.user.id)

    return render(request, 'tasks2.html', {
        'created_tasks': created_tasks,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'users': users,
        'now': timezone.now()  # Pass current date for deadline comparison
    })

@login_required
def completed_tasks_view(request):
    # Show completed tasks page
    # Get tasks assigned to the current user that are completed
    completed_assignments = TaskAssignment.objects.filter(
        assigned_to=request.user,
        completed=True
    ).select_related('task').order_by('-completed_at')

    # Get tasks created by the current user that are completed
    created_completed_tasks = Task.objects.filter(
        created_by=request.user,
        status='COMPLETED'
    ).prefetch_related('assignments').order_by('-completed_at')

    return render(request, 'completed_tasks.html', {
        'completed_assignments': completed_assignments,
        'created_completed_tasks': created_completed_tasks,
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'now': timezone.now()  # Pass current date for consistency
    })

@login_required
def notif_view(request):
    # Get all notifications for the current user
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at')

    # Automatically mark all unread notifications as read when viewing the notifications page
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)

    return render(request, 'notif.html', {
        'user': request.user,
        'profile': request.user.profile if hasattr(request.user, 'profile') else None,
        'notifications': notifications
    })

@login_required
def create_task_view(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        priority = request.POST.get('priority', 'MEDIUM')
        deadline = request.POST.get('deadline')
        assignees = request.POST.get('assignees')  # This is from the select2 multiple select

        if not title:
            return JsonResponse({
                'status': 'error',
                'message': 'Task title is required'
            }, status=400)

        try:
            # Process assignees from the select2 multiple select
            assignee_ids = []
            if assignees:
                try:
                    assignee_ids = json.loads(assignees)
                except json.JSONDecodeError:
                    # If not JSON, try to parse as a list
                    if isinstance(assignees, list):
                        assignee_ids = assignees
                    else:
                        # Try to split by comma if it's a string
                        assignee_ids = [aid.strip() for aid in assignees.split(',') if aid.strip()]


            created_task_ids = []

            # Create INDIVIDUAL task for each assignee (not shared)
            for assignee_id in assignee_ids:
                try:
                    user = User.objects.get(id=assignee_id)

                    # Create separate task instance for this assignee
                    task = Task.objects.create(
                        title=title,
                        description=description,
                        priority=priority,
                        created_by=request.user,
                        deadline=deadline if deadline else None
                    )

                    # Create task assignment (one assignment per task now)
                    assignment = TaskAssignment.objects.create(
                        task=task,
                        assigned_to=user
                    )

                    # Create notification for the assignee
                    Notification.objects.create(
                        user=user,
                        notification_type='task',
                        title='New Task Assigned',
                        message=f"You have been assigned a new task: {task.title}",
                        link=f'/tasks/'
                    )

                    created_task_ids.append(task.id)
                except User.DoesNotExist:
                    continue
                except Exception:
                    logging.getLogger(__name__).warning('Could not create an assigned task.')

            return JsonResponse({
                'status': 'success',
                'message': f'Created {len(created_task_ids)} individual task(s) successfully',
                'task_ids': created_task_ids
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def assign_task_view(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        priority = request.POST.get('priority', 'MEDIUM')
        deadline = request.POST.get('deadline')
        assignee_ids = request.POST.getlist('assignee_ids[]')

        if not title:
            return JsonResponse({
                'status': 'error',
                'message': 'Task title is required'
            }, status=400)

        try:
            created_task_ids = []

            # Create INDIVIDUAL task for each assignee (not shared)
            for assignee_id in assignee_ids:
                try:
                    user = User.objects.get(id=assignee_id)

                    # Create separate task instance for this assignee
                    task = Task.objects.create(
                        title=title,
                        description=description,
                        priority=priority,
                        created_by=request.user,
                        deadline=deadline if deadline else None
                    )

                    # Create task assignment (one assignment per task)
                    TaskAssignment.objects.create(
                        task=task,
                        assigned_to=user
                    )

                    # Create notification for the assignee
                    Notification.objects.create(
                        user=user,
                        notification_type='task',
                        title='New Task Assigned',
                        message=f"You have been assigned a new task: {task.title}",
                        link=f'/tasks/'
                    )

                    created_task_ids.append(task.id)
                except User.DoesNotExist:
                    continue

            return JsonResponse({
                'status': 'success',
                'message': f'Created {len(created_task_ids)} individual task(s) successfully',
                'task_ids': created_task_ids
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def complete_task_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')

        try:
            # Find the task assignment for this user
            assignment = TaskAssignment.objects.get(
                task_id=task_id,
                assigned_to=request.user
            )

            # Mark the assignment as completed
            assignment.completed = True
            assignment.completed_at = timezone.now()
            assignment.save()

            # Mark the task itself as completed (since each task has only one assignee now)
            task = Task.objects.get(id=task_id)
            task.status = 'COMPLETED'
            task.completed_at = timezone.now()
            task.save()

            # Notify the task creator
            Notification.objects.create(
                user=task.created_by,
                notification_type='task',
                title='Task Completed',
                message=f"{request.user.get_full_name() or request.user.username} completed task: {task.title}",
                link=f'/tasks2/'
            )

            return JsonResponse({
                'status': 'success',
                'message': 'Task marked as completed'
            })
        except TaskAssignment.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task assignment not found'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def cancel_task_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')

        try:
            # Verify the user is the creator of the task
            task = Task.objects.get(id=task_id, created_by=request.user)

            # Mark the task as cancelled
            task.status = 'CANCELLED'
            task.save()

            # Notify all assignees
            for assignment in task.assignments.all():
                Notification.objects.create(
                    user=assignment.assigned_to,
                    notification_type='task',
                    title='Task Cancelled',
                    message=f"The task '{task.title}' has been cancelled by {request.user.get_full_name() or request.user.username}.",
                    link=f'/tasks/'
                )

            return JsonResponse({
                'status': 'success',
                'message': 'Task cancelled successfully'
            })
        except Task.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task not found or you are not the creator'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def delete_task_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')
        task_ids_json = request.POST.get('task_ids')

        try:
            if task_id:
                # Single task deletion
                # Verify the user is the creator of the task
                task = Task.objects.get(id=task_id, created_by=request.user)

                # Store task title for notification
                task_title = task.title

                # Get all assignees before deletion
                assignees = [assignment.assigned_to for assignment in task.assignments.all()]

                # Delete the task (this will cascade delete all assignments)
                task.delete()

                # Notify all assignees about the deletion
                for user in assignees:
                    Notification.objects.create(
                        user=user,
                        notification_type='task',
                        title='Task Deleted',
                        message=f"The task '{task_title}' has been deleted by {request.user.get_full_name() or request.user.username}.",
                        link=f'/tasks/'
                    )
            elif task_ids_json:
                # Bulk task deletion from JSON string
                try:
                    task_ids = json.loads(task_ids_json)
                    deleted_count = 0
                    for task_id in task_ids:
                        try:
                            task = Task.objects.get(id=task_id, created_by=request.user)

                            # Store task title for notification
                            task_title = task.title

                            # Get all assignees before deletion
                            assignees = [assignment.assigned_to for assignment in task.assignments.all()]

                            # Delete the task (this will cascade delete all assignments)
                            task.delete()
                            deleted_count += 1

                            # Notify all assignees about the deletion
                            for user in assignees:
                                Notification.objects.create(
                                    user=user,
                                    notification_type='task',
                                    title='Task Deleted',
                                    message=f"The task '{task_title}' has been deleted by {request.user.get_full_name() or request.user.username}.",
                                    link=f'/tasks/'
                                )
                        except Task.DoesNotExist:
                            continue

                    if deleted_count == 0:
                        return JsonResponse({
                            'status': 'error',
                            'message': 'No tasks were deleted. You may not be the creator of these tasks.'
                        }, status=404)
                except json.JSONDecodeError:
                    return JsonResponse({
                        'status': 'error',
                        'message': 'Invalid task_ids JSON format'
                    }, status=400)
            else:
                return JsonResponse({
                    'status': 'error',
                    'message': 'No task ID provided'
                }, status=400)

            return JsonResponse({
                'status': 'success',
                'message': 'Task deleted successfully'
            })
        except Task.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task not found or you are not the creator'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def update_task_progress_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')
        progress = request.POST.get('progress', 0)
        status = request.POST.get('status')
        notes = request.POST.get('notes')


        try:
            # Convert progress to integer
            try:
                progress = int(progress)
                # Ensure progress is between 0 and 100
                progress = max(0, min(100, progress))
            except (ValueError, TypeError):
                progress = 0

            # Find the task assignment for this user
            assignment = TaskAssignment.objects.get(
                task_id=task_id,
                assigned_to=request.user
            )


            # Update the task status and progress
            task = assignment.task
            old_status = task.status
            task.status = status
            task.progress = progress

            # If the task is being marked as completed
            if status == 'COMPLETED' and old_status != 'COMPLETED':
                task.completed_at = timezone.now()
                task.progress = 100  # Ensure progress is 100% when completed
                assignment.completed = True
                assignment.completed_at = timezone.now()
            # If the task is being unmarked as completed
            elif status != 'COMPLETED' and old_status == 'COMPLETED':
                task.completed_at = None
                assignment.completed = False
                assignment.completed_at = None

            task.save()
            assignment.save()


            # Add a note if provided
            if notes:
                # Save the note to the database
                from .models import TaskNote
                note_obj = TaskNote.objects.create(
                    task=task,
                    user=request.user,
                    note=notes
                )

                # Create notification for task creator
                if task.created_by != request.user:
                    Notification.objects.create(
                        user=task.created_by,
                        notification_type='task',
                        title='Task Progress Updated',
                        message=f"Progress update on task '{task.title}': {progress}% complete - {notes}",
                        link=f'/tasks2/'
                    )

            return JsonResponse({
                'status': 'success',
                'message': 'Task progress updated successfully',
                'task_status': task.status,
                'task_progress': task.progress,
                'task_id': task.id
            })
        except TaskAssignment.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task assignment not found'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def update_task_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')
        title = request.POST.get('title')
        description = request.POST.get('description')
        priority = request.POST.get('priority')
        status = request.POST.get('status')
        deadline = request.POST.get('deadline')
        assignees = request.POST.get('assignees')

        if not title:
            return JsonResponse({
                'status': 'error',
                'message': 'Task title is required'
            }, status=400)

        try:
            # Verify the user is the creator of the task
            task = Task.objects.get(id=task_id, created_by=request.user)

            # Update task details
            task.title = title
            task.description = description
            task.priority = priority

            # Update status
            old_status = task.status
            task.status = status

            # If the task is being marked as completed
            if status == 'COMPLETED' and old_status != 'COMPLETED':
                task.completed_at = timezone.now()
            # If the task is being unmarked as completed
            elif status != 'COMPLETED' and old_status == 'COMPLETED':
                task.completed_at = None

            # Update deadline
            task.deadline = deadline if deadline else None

            # Save the task
            task.save()

            # Update assignees if provided
            if assignees:
                try:
                    assignee_ids = json.loads(assignees)

                    # Get current assignees
                    current_assignees = set(task.assignments.values_list('assigned_to_id', flat=True))
                    new_assignees = set(assignee_ids)

                    # Remove assignments for users no longer assigned
                    to_remove = current_assignees - new_assignees
                    if to_remove:
                        TaskAssignment.objects.filter(task=task, assigned_to_id__in=to_remove).delete()

                    # Add new assignments
                    to_add = new_assignees - current_assignees
                    for user_id in to_add:
                        try:
                            user = User.objects.get(id=user_id)
                            TaskAssignment.objects.create(
                                task=task,
                                assigned_to=user
                            )

                            # Create notification for the new assignee
                            Notification.objects.create(
                                user=user,
                                notification_type='task',
                                title='New Task Assigned',
                                message=f"You have been assigned a task: {task.title}",
                                link=f'/tasks/'
                            )
                        except User.DoesNotExist:
                            continue
                except json.JSONDecodeError:
                    pass

            return JsonResponse({
                'status': 'success',
                'message': 'Task updated successfully',
                'task_id': task.id
            })
        except Task.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task not found or you do not have permission to edit it'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def reopen_task_view(request):
    if request.method == 'POST':
        task_id = request.POST.get('task_id')

        try:
            # Find the task
            task = Task.objects.get(id=task_id)

            # Verify the user has permission to reopen the task
            # Either they created it or they are assigned to it
            is_creator = task.created_by == request.user
            is_assignee = TaskAssignment.objects.filter(task=task, assigned_to=request.user).exists()

            if not (is_creator or is_assignee):
                return JsonResponse({
                    'status': 'error',
                    'message': 'You do not have permission to reopen this task'
                }, status=403)

            # Change task status from COMPLETED to IN_PROGRESS
            if task.status == 'COMPLETED':
                task.status = 'IN_PROGRESS'
                task.completed_at = None
                task.save()

                # If there are assignments, mark them as not completed
                for assignment in task.assignments.all():
                    if assignment.completed:
                        assignment.completed = False
                        assignment.completed_at = None
                        assignment.save()

                        # Notify the assignee that the task has been reopened
                        if assignment.assigned_to != request.user:
                            Notification.objects.create(
                                user=assignment.assigned_to,
                                notification_type='task',
                                title='Task Reopened',
                                message=f"The task '{task.title}' has been reopened by {request.user.get_full_name() or request.user.username}.",
                                link=f'/tasks/'
                            )

                # If the user reopening is not the creator, notify the creator
                if not is_creator:
                    Notification.objects.create(
                        user=task.created_by,
                        notification_type='task',
                        title='Task Reopened',
                        message=f"Your task '{task.title}' has been reopened by {request.user.get_full_name() or request.user.username}.",
                        link=f'/tasks2/'
                    )

                return JsonResponse({
                    'status': 'success',
                    'message': 'Task reopened successfully'
                })
            else:
                return JsonResponse({
                    'status': 'error',
                    'message': 'Task is not in completed status'
                }, status=400)

        except Task.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task not found'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def get_task_details_view(request):
    if request.method == 'GET':
        task_id = request.GET.get('task_id')

        try:
            # Find the task
            task = Task.objects.get(id=task_id)

            # Check if the user has permission to view this task
            is_creator = task.created_by == request.user
            is_assignee = TaskAssignment.objects.filter(task=task, assigned_to=request.user).exists()

            if not (is_creator or is_assignee):
                return JsonResponse({
                    'status': 'error',
                    'message': 'You do not have permission to view this task'
                }, status=403)

            # Get task assignment if the user is an assignee
            assignment = None
            if is_assignee:
                assignment = TaskAssignment.objects.get(task=task, assigned_to=request.user)

            # Import localtime for proper timezone conversion
            from django.utils.timezone import localtime

            # Format the task data with proper timezone conversion
            task_data = {
                'id': task.id,
                'title': task.title,
                'description': task.description,
                'priority': task.priority,
                'status': task.status,
                'progress': task.progress,
                'created_on': localtime(task.created_at).strftime('%b %d, %Y at %I:%M %p'),
                'deadline': task.deadline.strftime('%b %d, %Y') if task.deadline else 'No deadline',
                'completed_at': localtime(task.completed_at).strftime('%b %d, %Y at %I:%M %p') if task.completed_at else None,
                'created_by': task.created_by.get_full_name() or task.created_by.username,
                'created_by_department': task.created_by.profile.department if hasattr(task.created_by, 'profile') else '',
                'created_by_role': task.created_by.profile.role if hasattr(task.created_by, 'profile') else '',
                'assigned_to': ', '.join([a.assigned_to.get_full_name() or a.assigned_to.username for a in task.assignments.all()])
            }

            # Format assignees with department and role information
            # If user is the creator, show all assignees
            # If user is an assignee, show only themselves
            assignees = []
            if is_creator:
                # Creator sees all assignees
                for assignment_item in task.assignments.all():
                    assignee = assignment_item.assigned_to
                    assignees.append({
                        'id': assignee.id,
                        'name': assignee.get_full_name() or assignee.username,
                        'department': assignee.profile.department if hasattr(assignee, 'profile') else '',
                        'role': assignee.profile.role if hasattr(assignee, 'profile') else '',
                        'completed': assignment_item.completed,
                        'completed_at': localtime(assignment_item.completed_at).strftime('%b %d, %Y at %I:%M %p') if assignment_item.completed_at else None
                    })
            elif is_assignee:
                # Assignee only sees themselves
                assignees.append({
                    'id': request.user.id,
                    'name': request.user.get_full_name() or request.user.username,
                    'department': request.user.profile.department if hasattr(request.user, 'profile') else '',
                    'role': request.user.profile.role if hasattr(request.user, 'profile') else '',
                    'completed': assignment.completed,
                    'completed_at': localtime(assignment.completed_at).strftime('%b %d, %Y at %I:%M %p') if assignment.completed_at else None
                })
            task_data['assignees'] = assignees
            task_data['is_creator'] = is_creator  # Add flag to indicate if user is creator

            # Prepare timeline data
            timeline = []

            # Add task creation
            timeline.append({
                'date': localtime(task.created_at).strftime('%b %d, %Y - %I:%M %p'),
                'title': 'Task Created',
                'description': f'Task was created by {task.created_by.get_full_name() or task.created_by.username}'
            })

            # Add assignment events
            # If creator, show all assignments; if assignee, show only their own
            for a in task.assignments.all():
                # Creators see all assignments, assignees only see their own
                if is_creator or (is_assignee and a.assigned_to == request.user):
                    timeline.append({
                        'date': localtime(a.assigned_at).strftime('%b %d, %Y - %I:%M %p'),
                        'title': 'Task Assigned',
                        'description': f'Task was assigned to {a.assigned_to.get_full_name() or a.assigned_to.username}'
                    })

                    # Add completion event if completed
                    if a.completed and a.completed_at:
                        timeline.append({
                            'date': localtime(a.completed_at).strftime('%b %d, %Y - %I:%M %p'),
                            'title': 'Task Completed',
                            'description': f'Task was completed by {a.assigned_to.get_full_name() or a.assigned_to.username}'
                        })

            # Add task notes to timeline
            # Assignees only see their own notes, creator sees all
            from .models import TaskNote
            for note in task.notes.all():
                if is_creator or (is_assignee and note.user == request.user):
                    timeline.append({
                        'date': localtime(note.created_at).strftime('%b %d, %Y - %I:%M %p'),
                        'title': 'Progress Note',
                        'description': f'{note.user.get_full_name() or note.user.username}: {note.note}'
                    })

            # Sort timeline by date (newest first)
            from datetime import datetime
            timeline.sort(key=lambda x: datetime.strptime(x['date'], '%b %d, %Y - %I:%M %p'), reverse=True)

            return JsonResponse({
                'status': 'success',
                'task': task_data,
                'timeline': timeline
            })
        except Task.DoesNotExist:
            return JsonResponse({
                'status': 'error',
                'message': 'Task not found'
            }, status=404)
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=500)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

@login_required
def update_documents_layout(request):
    """Save the user's preferred documents list layout (table | card)."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

    layout = (request.POST.get('layout') or '').strip().lower()
    valid = {c[0] for c in Profile.DOCUMENTS_LAYOUT_CHOICES}
    if layout not in valid:
        return JsonResponse({'status': 'error', 'message': 'Invalid layout'}, status=400)

    profile = request.user.profile
    profile.documents_layout = layout
    profile.save(update_fields=['documents_layout'])
    return JsonResponse({'status': 'success', 'layout': layout})


@login_required
def update_theme(request):
    """Save the user's preferred color theme (light | dark)."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

    theme = (request.POST.get('theme') or '').strip().lower()
    valid = {c[0] for c in Profile.THEME_CHOICES}
    if theme not in valid:
        return JsonResponse({'status': 'error', 'message': 'Invalid theme'}, status=400)

    profile = request.user.profile
    profile.theme = theme
    profile.save(update_fields=['theme'])
    return JsonResponse({'status': 'success', 'theme': theme})


@login_required
def profile_view(request):
    user = request.user
    profile = user.profile

    # Calculate user statistics
    # Task statistics
    total_tasks_assigned = TaskAssignment.objects.filter(assigned_to=user).count()
    completed_tasks = TaskAssignment.objects.filter(assigned_to=user, task__status='COMPLETED').count()
    pending_tasks = TaskAssignment.objects.filter(assigned_to=user, task__status='PENDING').count()

    # Document statistics
    total_documents_created = Document.objects.filter(created_by=user).count()
    total_documents_received = DocumentRecipient.objects.filter(user=user).count()
    total_documents = total_documents_created + total_documents_received

    # Current month documents
    current_month = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_documents_created = Document.objects.filter(
        created_by=user,
        created_at__gte=current_month
    ).count()
    monthly_documents_received = DocumentRecipient.objects.filter(
        user=user,
        document__created_at__gte=current_month
    ).count()
    monthly_documents = monthly_documents_created + monthly_documents_received

    # Task completion rate
    completion_rate = 0
    if total_tasks_assigned > 0:
        completion_rate = round((completed_tasks / total_tasks_assigned) * 100)

    # Tasks created by user
    total_tasks_created = Task.objects.filter(created_by=user).count()

    stats = {
        'total_tasks_assigned': total_tasks_assigned,
        'total_tasks_created': total_tasks_created,
        'completed_tasks': completed_tasks,
        'pending_tasks': pending_tasks,
        'completion_rate': completion_rate,
        'total_documents': total_documents,
        'monthly_documents': monthly_documents,
    }

    if request.method == 'POST':
        # Check which form was submitted
        if 'layout_submit' in request.POST:
            layout = (request.POST.get('documents_layout') or '').strip().lower()
            valid = {c[0] for c in Profile.DOCUMENTS_LAYOUT_CHOICES}
            if layout in valid:
                profile.documents_layout = layout
                profile.save(update_fields=['documents_layout'])
                messages.success(request, 'Documents layout preference saved.')
            else:
                messages.error(request, 'Invalid layout preference.')
            return redirect('profile')

        if 'theme_submit' in request.POST:
            theme = (request.POST.get('theme') or '').strip().lower()
            valid = {c[0] for c in Profile.THEME_CHOICES}
            if theme in valid:
                profile.theme = theme
                profile.save(update_fields=['theme'])
                messages.success(request, 'Theme preference saved.')
            else:
                messages.error(request, 'Invalid theme preference.')
            return redirect('profile')

        if 'profile_submit' in request.POST:
            # Profile form submission - only save profile_image
            form = ProfileForm(request.POST, request.FILES, instance=profile, user=user)
            password_form = CustomPasswordChangeForm(user=user)

            if form.is_valid():
                form.save()
                # Check if a file was actually uploaded
                if 'profile_image' in request.FILES:
                    messages.success(request, 'Profile image updated successfully!')
                else:
                    messages.info(request, 'No new image selected.')
                return redirect('profile')
            else:
                # Display form errors for debugging
                error_messages = []
                for field, errors in form.errors.items():
                    for error in errors:
                        error_messages.append(f"{field}: {error}")
                if error_messages:
                    messages.error(request, 'Form errors: ' + ', '.join(error_messages))
                else:
                    messages.error(request, 'Please correct the errors below.')

        elif 'password_submit' in request.POST:
            # Password form submission
            password_form = CustomPasswordChangeForm(user=user, data=request.POST)
            form = ProfileForm(instance=profile, user=user)

            if password_form.is_valid():
                password_form.save()
                profile = request.user.profile
                if profile.must_change_password:
                    profile.must_change_password = False
                    profile.save(update_fields=['must_change_password'])
                messages.success(request, 'Password changed successfully!')
                return redirect('profile')
            else:
                messages.error(request, 'Please correct the password errors below.')
        else:
            form = ProfileForm(instance=profile, user=user)
            password_form = CustomPasswordChangeForm(user=user)
    else:
        form = ProfileForm(instance=profile, user=user)
        password_form = CustomPasswordChangeForm(user=user)

    return render(request, 'profile.html', {
        'form': form,
        'password_form': password_form,
        'stats': stats
    })

@login_required
def profile_update(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user.profile)
        if form.is_valid():
            form.save()
            return redirect('profile')
    else:
        form = ProfileForm(instance=request.user.profile)
    return render(request, 'profile.html', {'form': form})

@login_required
def delete_documents_view(request):
    if request.method == 'POST':
        document_ids = request.POST.getlist('document_ids[]')
        try:
            # Only delete documents that were created by the current user
            documents = Document.objects.filter(
                id__in=document_ids,
                created_by=request.user
            )

            # Get the tracking numbers of documents to be deleted
            tracking_numbers = list(documents.values_list('tracking_number', flat=True))

            # Delete both outgoing and incoming documents with these tracking numbers
            Document.objects.filter(tracking_number__in=tracking_numbers).delete()

            return JsonResponse({
                'status': 'success',
                'message': f'Successfully deleted {len(document_ids)} document(s)'
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=400)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

def receive_documents_for_trackings(user, tracking_numbers):
    """
    Mark documents as received for this user (same rules as receive_document_view).

    Returns:
        (True, count) on success, or (False, error_message) on failure.
    """
    if not tracking_numbers:
        return False, 'No documents selected.'

    tn_list = [t for t in tracking_numbers if t]
    if not tn_list:
        return False, 'No documents selected.'

    base_query = DocumentRecipient.objects.filter(
        document__tracking_number__in=tn_list,
        user=user,
        is_received=False,
        status='PENDING',
    ).select_related('document')

    recipient_links = []
    for link in base_query:
        doc = link.document
        if doc.workflow_type == 'SEQUENTIAL':
            active_recipient = DocumentRecipient.objects.filter(
                document=doc,
                status='PENDING',
                is_received=True,
            ).exists()
            if active_recipient:
                continue
            recipients_in_sequence = doc.recipients.filter(
                status='PENDING',
            ).order_by('sequence')
            next_recipient = recipients_in_sequence.filter(is_received=False).first()
            if next_recipient and next_recipient.user == user:
                recipient_links.append(link)
        elif doc.workflow_type == 'COLLABORATIVE':
            recipient_links.append(link)
        else:
            recipient_links.append(link)

    if not recipient_links:
        return False, (
            'No valid documents found or you are not the current recipient for sequential documents.'
        )

    for recipient_link in recipient_links:
        recipient_link.is_received = True
        recipient_link.is_incoming = False
        recipient_link.save()
        if recipient_link.document.status == 'PENDING':
            recipient_link.document.status = 'IN_PROGRESS'
            recipient_link.document.save()
        action_msg = 'Received Document'
        wf = recipient_link.document.workflow_type
        if wf == 'SEQUENTIAL':
            action_msg += ' (Sequential Workflow)'
        elif wf == 'COLLABORATIVE':
            action_msg += ' (Collaborative Workflow)'
        else:
            action_msg += ' (Parallel Workflow)'
        DocumentAction.objects.create(
            document=recipient_link.document,
            action=action_msg,
            performed_by=user,
        )

    return True, len(recipient_links)


@login_required
def receive_document_view(request):
    if request.method == 'POST':
        tracking_numbers = request.POST.getlist('document_ids[]')

        if not tracking_numbers:
            return JsonResponse({'status': 'error', 'message': 'No documents selected'}, status=400)

        try:
            ok, payload = receive_documents_for_trackings(request.user, tracking_numbers)
            if not ok:
                return JsonResponse({'status': 'error', 'message': payload}, status=400)
            messages.success(request, f'Successfully received {payload} documents')
            return JsonResponse({'status': 'success', 'redirect_url': reverse('mydoc')})
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=400)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)

def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        department = request.POST.get('department')
        role = request.POST.get('role')

        # Check if username already exists
        if User.objects.filter(username=username).exists():
            messages.error(request, 'Username already exists')
            return redirect('register')

        # Create user
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name
        )

        # Create profile
        Profile.objects.create(
            user=user,
            department=department,
            role=role
        )

        messages.success(request, 'Registration successful! Please login.')
        return redirect('login')

    return render(request, 'register.html')

@login_required
def get_notifications(request):
    # Get the 10 most recent notifications for the current user
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at')[:10]
    data = [{
        'id': n.id,
        'type': n.notification_type,
        'title': n.title,
        'message': n.message,
        'link': n.link,
        'is_read': n.is_read,
        'created_at': n.created_at.strftime('%Y-%m-%d %H:%M:%S')
    } for n in notifications]
    return JsonResponse({'notifications': data})

@login_required
def mark_notification_read(request, notification_id):
    try:
        notification = Notification.objects.get(id=notification_id, user=request.user)
        notification.is_read = True
        notification.save()
        return JsonResponse({'status': 'success'})
    except Notification.DoesNotExist:
        return JsonResponse({'status': 'error'}, status=404)

@login_required
def mark_all_notifications_read(request):
    """Mark all notifications as read for the current user."""
    count = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)

    return JsonResponse({'status': 'success', 'count': count})

@login_required
def delete_all_notifications(request):
    Notification.objects.filter(user=request.user).delete()
    return JsonResponse({'status': 'success'})

@login_required
def get_document_data(request, document_id):
    """Get document data in JSON format for modal refresh"""
    try:
        document = Document.objects.get(id=document_id)

        if not user_can_access_document(request.user, document):
            return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

        file_url = document_file_path(document) if document.file else '#'
        download_url = document_file_path(document, download=True) if document.file else '#'

        return JsonResponse({
            'status': 'success',
            'file_url': file_url,
            'download_url': download_url,
            'file_name': document.file_name or 'Document',
            'title': document.title,
            'tracking_number': document.tracking_number,
            'qr_embedded': document.qr_embedded,
            'qr_placement': document.qr_placement or '',
        })

    except Document.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Document not found'}, status=404)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


@login_required
def serve_document_file(request, document_id):
    """
    Authenticated document file access.
    Always streams through Django (local or S3) so the browser stays on
    /document/<id>/file/ and never lands on a raw bucket URL.
    """
    try:
        document = Document.objects.select_related('created_by').get(id=document_id)
    except Document.DoesNotExist:
        raise Http404('Document not found')

    if not user_can_access_document(request.user, document):
        return HttpResponseForbidden('Access denied')

    if not document.file:
        raise Http404('File not found')

    download = request.GET.get('download') in ('1', 'true', 'yes')
    filename = document.file_name or os.path.basename(document.file.name)
    # Keep filename ASCII-safe for Content-Disposition
    safe_name = quote(filename)
    disposition_type = 'attachment' if download else 'inline'
    content_disposition = f"{disposition_type}; filename*=UTF-8''{safe_name}"

    try:
        file_handle = document.file.open('rb')
    except Exception as e:
        logging.getLogger(__name__).error('Open file failed.')
        raise Http404('File not found')

    content_type, _ = mimetypes.guess_type(filename)
    response = FileResponse(file_handle, content_type=content_type or 'application/octet-stream')
    response['Content-Disposition'] = content_disposition
    response['X-Frame-Options'] = 'SAMEORIGIN'
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
def serve_profile_avatar(request, user_id):
    """Serve a profile image to any authenticated user (avatars are not public)."""
    try:
        profile = Profile.objects.select_related('user').get(user_id=user_id)
    except Profile.DoesNotExist:
        raise Http404('Profile not found')

    if not profile.profile_image:
        raise Http404('Avatar not found')

    filename = os.path.basename(profile.profile_image.name)
    content_type, _ = mimetypes.guess_type(filename)
    content_disposition = f"inline; filename*=UTF-8''{quote(filename)}"

    try:
        file_handle = profile.profile_image.open('rb')
    except Exception as e:
        logging.getLogger(__name__).error('Avatar open failed.')
        raise Http404('Avatar not found')

    response = FileResponse(file_handle, content_type=content_type or 'image/jpeg')
    response['Content-Disposition'] = content_disposition
    response['Cache-Control'] = 'private, max-age=300'
    return response


def _read_document_file_bytes(document):
    with document.file.open('rb') as fh:
        return fh.read()


def _parse_signature_bytes(request):
    """Accept multipart file `signature` or data-URL / raw base64 in POST `signature_data`."""
    uploaded = request.FILES.get('signature')
    if uploaded:
        raw = uploaded.read()
        if len(raw) > MAX_SIGNATURE_UPLOAD_BYTES:
            raise ValueError('Signature image must be 2MB or smaller')
        return normalize_signature_png(raw)

    data = (request.POST.get('signature_data') or '').strip()
    if not data:
        raise ValueError('Signature image is required')
    if data.startswith('data:'):
        match = re.match(r'^data:image/[^;]+;base64,(.+)$', data, re.DOTALL)
        if not match:
            raise ValueError('Invalid signature data URL')
        raw = base64.b64decode(match.group(1))
    else:
        raw = base64.b64decode(data)
    if len(raw) > MAX_SIGNATURE_UPLOAD_BYTES:
        raise ValueError('Signature image must be 2MB or smaller')
    return normalize_signature_png(raw)


def _signer_display_name(user):
    full = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return full or user.get_username()


@login_required
def document_sign_meta(request, document_id):
    try:
        document = Document.objects.select_related('created_by').get(id=document_id)
    except Document.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Document not found'}, status=404)

    if not user_can_mutate_document(request.user, document):
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

    if not document.file or not (document.file_name or document.file.name or '').lower().endswith('.pdf'):
        return JsonResponse({
            'status': 'error',
            'message': 'Only PDF documents can be signed',
            'is_pdf': False,
        }, status=400)

    try:
        pdf_bytes = _read_document_file_bytes(document)
        page_count = pdf_page_count(pdf_bytes)
    except Exception as e:
        logging.getLogger(__name__).error('sign-meta read failed.')
        return JsonResponse({'status': 'error', 'message': 'Could not read PDF'}, status=500)

    profile = getattr(request.user, 'profile', None)
    saved_url = ''
    if profile and profile.signature_image:
        saved_url = reverse('serve_own_signature')

    return JsonResponse({
        'status': 'success',
        'is_pdf': True,
        'page_count': page_count,
        'default_page': page_count,
        'signer_name': _signer_display_name(request.user),
        'has_saved_signature': bool(saved_url),
        'saved_signature_url': saved_url,
        'default_width': DEFAULT_WIDTH_NORM,
        'file_url': document_file_path(document),
    })


@login_required
def document_page_preview(request, document_id):
    try:
        document = Document.objects.select_related('created_by').get(id=document_id)
    except Document.DoesNotExist:
        raise Http404('Document not found')

    if not user_can_mutate_document(request.user, document):
        return HttpResponseForbidden('Access denied')

    if not document.file:
        raise Http404('File not found')

    try:
        page = int(request.GET.get('page', '1'))
    except (TypeError, ValueError):
        page = 1
    page_index = max(0, page - 1)

    try:
        pdf_bytes = _read_document_file_bytes(document)
        png_bytes, page_count = render_pdf_page_png(pdf_bytes, page_index)
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    except Exception as e:
        logging.getLogger(__name__).error('page-preview failed.')
        return HttpResponse('Could not render page', status=500)

    response = HttpResponse(png_bytes, content_type='image/png')
    response['X-Page-Count'] = str(page_count)
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
def document_sign_view(request, document_id):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

    try:
        document = Document.objects.select_related('created_by').get(id=document_id)
    except Document.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Document not found'}, status=404)

    if not user_can_mutate_document(request.user, document):
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

    if not document.file or not (document.file_name or document.file.name or '').lower().endswith('.pdf'):
        return JsonResponse({'status': 'error', 'message': 'Only PDF documents can be signed'}, status=400)

    try:
        page = int(request.POST.get('page', '1'))
        x_norm = float(request.POST.get('x', '0.1'))
        y_norm = float(request.POST.get('y', '0.7'))
        width_norm = float(request.POST.get('width', str(DEFAULT_WIDTH_NORM)))
        height_raw = request.POST.get('height')
        height_norm = float(height_raw) if height_raw not in (None, '') else None
    except (TypeError, ValueError):
        return JsonResponse({'status': 'error', 'message': 'Invalid placement values'}, status=400)

    page_index = max(0, page - 1)
    signer_name = _signer_display_name(request.user)
    signed_at = timezone.now()
    precomposed = request.POST.get('precomposed') in ('1', 'true', 'yes', 'on')

    try:
        sig_png = _parse_signature_bytes(request)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

    try:
        pdf_bytes = _read_document_file_bytes(document)
        stamped = embed_signature_in_pdf_bytes(
            pdf_bytes,
            page_index=page_index,
            x_norm=x_norm,
            y_norm=y_norm,
            width_norm=width_norm,
            height_norm=height_norm,
            precomposed=precomposed,
            sig_png_bytes=sig_png,
            signer_name=signer_name,
            signed_at=signed_at,
        )
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    except Exception as e:
        logging.getLogger(__name__).error('PDF sign failed.')
        return JsonResponse({'status': 'error', 'message': 'Could not stamp PDF'}, status=500)

    if not getattr(settings, 'USE_S3', False):
        from pathlib import Path
        media_root = Path(settings.MEDIA_ROOT)
        media_root.mkdir(parents=True, exist_ok=True)
        (media_root / 'documents').mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    new_filename = f"{document.tracking_number}_{timestamp}.pdf"

    if document.file:
        try:
            document.file.delete(save=False)
        except Exception:
            pass

    document.file.save(new_filename, ContentFile(stamped), save=False)
    document.file_name = new_filename
    document.save()

    related_documents = Document.objects.filter(tracking_number=document.tracking_number)
    for related_doc in related_documents:
        if related_doc.id == document.id:
            continue
        if related_doc.file:
            try:
                related_doc.file.delete(save=False)
            except Exception:
                pass
        related_doc.file = document.file
        related_doc.file_name = document.file_name
        related_doc.qr_embedded = document.qr_embedded
        related_doc.qr_placement = document.qr_placement
        related_doc.save()

    date_label = signed_at.strftime('%b %d, %Y')
    DocumentAction.objects.create(
        document=document,
        action=f'Signed: {signer_name} on {date_label}',
        performed_by=request.user,
    )

    return JsonResponse({
        'status': 'success',
        'message': 'Signature applied',
        'file_url': document_file_path(document),
        'signed_at': signed_at.isoformat(),
        'signer_name': signer_name,
    })


@login_required
def serve_own_signature(request):
    profile = getattr(request.user, 'profile', None)
    if not profile or not profile.signature_image:
        raise Http404('Signature not found')
    filename = os.path.basename(profile.signature_image.name)
    content_type, _ = mimetypes.guess_type(filename)
    try:
        file_handle = profile.signature_image.open('rb')
    except Exception:
        raise Http404('Signature not found')
    response = FileResponse(file_handle, content_type=content_type or 'image/png')
    response['Content-Disposition'] = f"inline; filename*=UTF-8''{quote(filename)}"
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
def profile_signature_view(request):
    """Save or clear the current user's saved signature image."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return JsonResponse({'status': 'error', 'message': 'Profile not found'}, status=404)

    wants_json = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or 'application/json' in (request.headers.get('Accept') or '')
        or request.POST.get('format') == 'json'
    )

    action = (request.POST.get('action') or 'save').strip().lower()
    if action == 'clear':
        if profile.signature_image:
            profile.signature_image.delete(save=False)
            profile.signature_image = None
            profile.save(update_fields=['signature_image'])
        if wants_json:
            return JsonResponse({'status': 'success', 'message': 'Signature cleared', 'has_saved_signature': False})
        messages.success(request, 'Saved signature cleared.')
        return redirect('profile')

    try:
        sig_png = _parse_signature_bytes(request)
    except Exception as e:
        if wants_json:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
        messages.error(request, str(e))
        return redirect('profile')

    if profile.signature_image:
        try:
            profile.signature_image.delete(save=False)
        except Exception:
            pass
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    profile.signature_image.save(
        f'sig_{request.user.id}_{timestamp}.png',
        ContentFile(sig_png),
        save=True,
    )
    if wants_json:
        return JsonResponse({
            'status': 'success',
            'message': 'Signature saved',
            'has_saved_signature': True,
            'saved_signature_url': reverse('serve_own_signature'),
        })
    messages.success(request, 'Signature saved.')
    return redirect('profile')


@login_required
def get_document_actions(request, document_id):
    try:
        document = Document.objects.get(id=document_id)
        if not user_can_access_document(request.user, document):
            return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)
        actions_list = []

        # Add document creation with initial remarks if any
        if document.remarks:
            actions_list.append({
                'action': f'Document created with remarks: {document.remarks}',
                'performed_by': document.created_by.get_full_name() or document.created_by.username,
                'timestamp': document.created_at.isoformat(),
                'type': 'creation'
            })
        else:
            actions_list.append({
                'action': 'Document created',
                'performed_by': document.created_by.get_full_name() or document.created_by.username,
                'timestamp': document.created_at.isoformat(),
                'type': 'creation'
            })

        # Fetch all document actions
        actions = DocumentAction.objects.filter(
            document__tracking_number=document.tracking_number
        ).order_by('-timestamp')

        for action in actions:
            actions_list.append({
                'action': action.action,
                'performed_by': action.performed_by.get_full_name() or action.performed_by.username,
                'timestamp': action.timestamp.isoformat(),
                'type': 'action'
            })

        # Add recipient actions with remarks if any
        recipients = DocumentRecipient.objects.filter(
            document__tracking_number=document.tracking_number,
            remarks__isnull=False
        ).exclude(remarks='').order_by('-updated_at')

        for recipient in recipients:
            actions_list.append({
                'action': f'Recipient remarks: {recipient.remarks}',
                'performed_by': recipient.user.get_full_name() or recipient.user.username,
                'timestamp': recipient.updated_at.isoformat() if recipient.updated_at else recipient.document.created_at.isoformat(),
                'type': 'recipient_remarks'
            })

        # Sort all actions by timestamp (newest first)
        actions_list.sort(key=lambda x: x['timestamp'], reverse=True)

        return JsonResponse({'status': 'success', 'actions': actions_list})
    except Document.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Document not found'}, status=404)

@login_required
def add_action_view(request):
    import logging
    logger = logging.getLogger(__name__)


    if request.method == 'POST':
        document_id = request.POST.get('document_id')
        action_text = request.POST.get('action')
        uploaded_files = request.FILES.getlist('attachments')


        if not document_id:
            logger.warning("add_action_view: Document ID is missing")
            return JsonResponse({'status': 'error', 'message': 'Document ID is required.'}, status=400)
        if not action_text:
            logger.warning("add_action_view: Action text is missing")
            return JsonResponse({'status': 'error', 'message': 'Action text is required.'}, status=400)

        try:
            # Convert document_id to integer and get the document
            document = Document.objects.get(id=int(document_id))

            if not user_can_mutate_document(request.user, document):
                return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

            # Create the action
            action = DocumentAction.objects.create(
                document=document,
                action=action_text,
                performed_by=request.user
            )

            # Handle file uploads if any
            if uploaded_files:
                # For now, we'll take the first uploaded file and update the main document
                # This ensures all users see the updated file
                main_file = uploaded_files[0]

                # Delete old file if it exists
                if document.file:
                    try:
                        document.file.delete()
                    except Exception as e:
                        # Log but don't fail if old file doesn't exist
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.warning('DART operation failed in add_action_view.')

                # Ensure media directory exists before saving (only for local storage)
                import os
                from django.conf import settings
                if not getattr(settings, 'USE_S3', False):
                    from pathlib import Path
                    media_root = Path(settings.MEDIA_ROOT)
                    media_root.mkdir(parents=True, exist_ok=True)
                    documents_dir = media_root / 'documents'
                    documents_dir.mkdir(parents=True, exist_ok=True)

                # Save new file to the main document with tracking number as filename

                try:
                    # Get file extension and create new filename using tracking number with timestamp
                    # Adding timestamp ensures unique filename and bypasses caching issues
                    from datetime import datetime
                    original_extension = os.path.splitext(main_file.name)[1]
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    new_filename = f"{document.tracking_number}_{timestamp}{original_extension}"

                    # Read file content
                    file_content = main_file.read()
                    main_file.seek(0)

                    prior_embedded = document.qr_embedded
                    prior_placement = (document.qr_placement or '').strip()

                    embed_qr = request.POST.get('embed_qr') == '1'
                    document.qr_embedded = False
                    document.qr_placement = ''
                    if embed_qr and original_extension.lower() == '.pdf':
                        raw_pl = (request.POST.get('qr_placement') or '').strip()
                        if raw_pl:
                            qr_placement = normalize_placement(raw_pl)
                        elif prior_embedded and prior_placement:
                            qr_placement = normalize_placement(prior_placement)
                        else:
                            qr_placement = normalize_placement(None)
                        verify_url = request.build_absolute_uri(
                            reverse(
                                'qr_document_resolve',
                                kwargs={'tracking_number': document.tracking_number},
                            )
                        )
                        try:
                            file_content = embed_qr_in_pdf_bytes(file_content, verify_url, qr_placement)
                            document.qr_embedded = True
                            document.qr_placement = qr_placement
                        except Exception as qr_err:
                            logger.warning('DART operation failed in add_action_view.')

                    # Save with new filename
                    from django.core.files.base import ContentFile
                    document.file.save(new_filename, ContentFile(file_content), save=False)
                    document.file_name = new_filename
                    document.save()

                except Exception as e:
                    logger.error('DART operation failed in add_action_view.')
                    return JsonResponse({'status': 'error', 'message': f'File upload failed: {str(e)}'}, status=500)

                # Verify file was saved
                if not document.file:
                    logger.error("File upload failed - file not saved to document")
                    return JsonResponse({'status': 'error', 'message': 'File upload failed - file not saved'}, status=500)


                # Update all documents with the same tracking number
                # This ensures all copies of the document (for different recipients) get updated
                related_documents = Document.objects.filter(tracking_number=document.tracking_number)
                for related_doc in related_documents:
                    if related_doc.id != document.id:  # Skip the one we already updated
                        if related_doc.file:
                            related_doc.file.delete()
                        related_doc.file = document.file
                        related_doc.file_name = document.file_name
                        related_doc.qr_embedded = document.qr_embedded
                        related_doc.qr_placement = document.qr_placement
                        related_doc.save()

                # Update action text to include file information
                action.action += f" [File updated to: {main_file.name}]"
                action.save()

                # Notify all users who have access to this document
                recipient_users = DocumentRecipient.objects.filter(
                    document__tracking_number=document.tracking_number
                ).values_list('user', flat=True).distinct()

                for user_id in recipient_users:
                    # Skip notification for the user who updated the file
                    if user_id == request.user.id:
                        continue

                    # Get the user and determine the correct route
                    try:
                        notify_user = User.objects.get(id=user_id)
                        notification_link = get_document_notification_link(document, notify_user)
                    except User.DoesNotExist:
                        notification_link = '/incoming/'

                    Notification.objects.create(
                        user_id=user_id,
                        notification_type='document',
                        title='Document Updated',
                        message=f"The document '{document.title}' has been updated with a new file",
                        link=notification_link
                    )

                # Handle additional files as attachments if more than one file is uploaded
                if len(uploaded_files) > 1:
                    import os
                    from django.conf import settings

                    # Create directory if it doesn't exist
                    upload_dir = os.path.join(settings.MEDIA_ROOT, 'action_attachments', str(document.id))
                    os.makedirs(upload_dir, exist_ok=True)

                    # Save additional files as attachments
                    for additional_file in uploaded_files[1:]:
                        file_path = os.path.join(upload_dir, additional_file.name)
                        with open(file_path, 'wb+') as destination:
                            for chunk in additional_file.chunks():
                                destination.write(chunk)

                        # Update action text to include additional file information
                        action.action += f" [Additional file: {additional_file.name}]"
                        action.save()

            message = 'Action added successfully.'
            if uploaded_files:
                message += f' File updated to: {main_file.name}'
            return JsonResponse({'status': 'success', 'message': message})
        except (ValueError, TypeError):
            return JsonResponse({'status': 'error', 'message': 'Invalid document ID format.'}, status=400)
        except Document.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': 'Document not found.'}, status=404)
        except Exception as e:
            logger.error('DART operation failed in add_action_view.')
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

    return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=400)

@login_required
def update_document(request):
    if request.method == 'POST':
        document_id = request.POST.get('document_id')
        file = request.FILES.get('file')

        try:
            document = Document.objects.get(id=document_id)

            if not user_can_mutate_document(request.user, document):
                return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

            if file:
                # Delete old file if it exists
                if document.file:
                    try:
                        document.file.delete()
                    except Exception as e:
                        # Log but don't fail if old file doesn't exist
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.warning('DART operation failed in update_document.')

                # Ensure media directory exists before saving (only for local storage)
                import os
                from django.conf import settings
                if not getattr(settings, 'USE_S3', False):
                    from pathlib import Path
                    media_root = Path(settings.MEDIA_ROOT)
                    media_root.mkdir(parents=True, exist_ok=True)
                    documents_dir = media_root / 'documents'
                    documents_dir.mkdir(parents=True, exist_ok=True)

                # Save new file
                document.file = file
                document.file_name = file.name
                document.save()

                # Verify file was saved
                if not document.file:
                    return JsonResponse({'status': 'error', 'message': 'File upload failed - file not saved'}, status=500)


                # Update all documents with the same tracking number
                # This ensures all copies of the document (for different recipients) get updated
                related_documents = Document.objects.filter(tracking_number=document.tracking_number)
                for related_doc in related_documents:
                    if related_doc.id != document.id:  # Skip the one we already updated
                        if related_doc.file:
                            related_doc.file.delete()
                        related_doc.file = document.file
                        related_doc.file_name = document.file_name
                        related_doc.save()

                # Create action record
                DocumentAction.objects.create(
                    document=document,
                    action=f"Document file updated to: {file.name}",
                    performed_by=request.user
                )

                # Notify all users who have access to this document
                recipient_users = DocumentRecipient.objects.filter(
                    document__tracking_number=document.tracking_number
                ).values_list('user', flat=True).distinct()

                for user_id in recipient_users:
                    # Skip notification for the user who updated the file
                    if user_id == request.user.id:
                        continue

                    # Get the user and determine the correct route
                    try:
                        notify_user = User.objects.get(id=user_id)
                        notification_link = get_document_notification_link(document, notify_user)
                    except User.DoesNotExist:
                        notification_link = '/incoming/'

                    Notification.objects.create(
                        user_id=user_id,
                        notification_type='document',
                        title='Document Updated',
                        message=f"The document '{document.title}' has been updated with a new file",
                        link=notification_link
                    )

                return JsonResponse({'status': 'success'})
            else:
                return JsonResponse({'status': 'error', 'message': 'No file provided'}, status=400)

        except Document.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': 'Document not found'}, status=404)

    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

@login_required
def forward_document_view(request):
    if request.method == 'POST':
        document_ids = request.POST.getlist('document_ids[]')
        recipient_ids = request.POST.getlist('recipient_ids[]')
        desired_action = request.POST.get('desired_action', '')
        remarks = request.POST.get('remarks', '')
        workflow_type = request.POST.get('workflow_type', 'PARALLEL')  # Default to parallel for forwards

        try:
            recipients = User.objects.filter(id__in=recipient_ids)
            documents = Document.objects.filter(id__in=document_ids)

            for document in documents:
                if not user_can_mutate_document(request.user, document):
                    return JsonResponse({
                        'status': 'error',
                        'message': f'Access denied for document {document.tracking_number}',
                    }, status=403)

                # Get the highest existing sequence number for this document
                max_sequence = DocumentRecipient.objects.filter(
                    document=document
                ).aggregate(models.Max('sequence'))['sequence__max'] or -1

                # For sequential forwarding, get the order of recipients
                recipient_order = request.POST.getlist('recipient_order[]', [])
                recipient_map = {str(r_id): idx for idx, r_id in enumerate(recipient_order)} if recipient_order else {}

                # Ensure the forwarding user has a DocumentRecipient record marked as outgoing
                # This makes the document appear in their outgoing list
                if not DocumentRecipient.objects.filter(document=document, user=request.user, is_incoming=False).exists():
                    DocumentRecipient.objects.create(
                        document=document,
                        user=request.user,
                        status='PENDING',
                        is_incoming=False,  # Mark as outgoing for the forwarding user
                        is_received=True,   # Already received by the forwarding user
                        sequence=0,
                        forwarded_by=request.user
                    )

                for idx, recipient in enumerate(recipients):
                    # Skip if recipient already has this document
                    if DocumentRecipient.objects.filter(document=document, user=recipient).exists():
                        continue

                    # Calculate sequence number for new recipient
                    if workflow_type == 'SEQUENTIAL':
                        sequence = max_sequence + 1 + recipient_map.get(str(recipient.id), idx)
                    else:  # PARALLEL
                        sequence = max_sequence + 1

                    # Create new recipient link
                    DocumentRecipient.objects.create(
                        document=document,
                        user=recipient,
                        status='PENDING',
                        is_incoming=True,
                        is_received=False,
                        sequence=sequence,
                        forwarded_by=request.user,
                        remarks=remarks
                    )

                    # Record the forward action
                    action_msg = f"Document forwarded to {recipient.get_full_name()} ({recipient.profile.department}, {recipient.profile.role})"
                    if desired_action:
                        action_msg += f" with action: {desired_action}"
                    if workflow_type == 'SEQUENTIAL':
                        action_msg += f" (Step {sequence + 1})"

                    DocumentAction.objects.create(
                        document=document,
                        action=action_msg,
                        performed_by=request.user
                    )

                    # Create notification for recipient
                    notification_link = get_document_notification_link(document, recipient)
                    Notification.objects.create(
                        user=recipient,
                        notification_type='document',
                        title='New Document Forwarded',
                        message=f"You have received a forwarded document: {document.title}",
                        link=notification_link
                    )

            return JsonResponse({'status': 'success', 'message': 'Documents forwarded successfully.'})

        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

@login_required
def close_document_view(request):
    if request.method == 'POST':
        document_ids = request.POST.getlist('document_ids[]')
        try:
            closed_docs = []

            # Path A: recipient closes their own received copy (existing workflow rules)
            recipient_links = DocumentRecipient.objects.filter(
                document_id__in=document_ids,
                user=request.user,
                status='PENDING',  # Only close documents that are pending
                is_received=True  # Only close documents that have been received
            ).select_related('document')

            # Update each recipient link
            for recipient_link in recipient_links:
                document = recipient_link.document

                # Check if user can act on this document
                if not recipient_link.can_act():
                    continue  # Skip if not the current recipient in sequential workflow

                # For collaborative workflow
                if document.workflow_type == 'COLLABORATIVE':
                    # Mark this recipient's copy as closed
                    recipient_link.status = 'CLOSED'
                    recipient_link.is_incoming = False  # Set is_incoming to False so it appears in allrec
                    recipient_link.save()

                    action_msg = f"Document marked as reviewed by {request.user.get_full_name() or request.user.username} (Collaborative workflow)"
                    DocumentAction.objects.create(
                        document=document,
                        action=action_msg,
                        performed_by=request.user
                    )

                    # Only the creator can close the document at document level
                    if request.user == document.created_by:
                        # In collaborative workflow, the creator can close the document at any time
                        document.status = 'CLOSED'
                        document.save()

                        # Also close ALL other recipient links for this document
                        DocumentRecipient.objects.filter(
                            document=document,
                            status='PENDING'
                        ).update(
                            status='CLOSED',
                            is_incoming=False
                        )

                        DocumentAction.objects.create(
                            document=document,
                            action="Document workflow completed - Creator has closed the document after collaborative review",
                            performed_by=request.user
                        )

                    closed_docs.append(document.id)

                # For parallel workflow
                elif document.workflow_type == 'PARALLEL':
                    # Mark only this recipient's copy as closed
                    recipient_link.status = 'CLOSED'
                    recipient_link.is_incoming = False  # Set is_incoming to False so it appears in allrec
                    recipient_link.save()

                    action_msg = f"Document marked as closed by {request.user.get_full_name() or request.user.username} (Parallel workflow)"
                    DocumentAction.objects.create(
                        document=document,
                        action=action_msg,
                        performed_by=request.user
                    )

                    # Check if ALL recipients who received the document have closed their copies
                    all_recipients = DocumentRecipient.objects.filter(document=document)
                    received_recipients = all_recipients.filter(is_received=True)
                    pending_recipients = all_recipients.filter(is_received=False, status='PENDING')

                    # Only close if: 1) At least one recipient received it, 2) All who received have closed, 3) No one is still pending/unreceived
                    if received_recipients.exists() and all(r.status == 'CLOSED' for r in received_recipients) and not pending_recipients.exists():
                        document.status = 'CLOSED'
                        document.save()

                        DocumentAction.objects.create(
                            document=document,
                            action="Document workflow completed - all recipients have closed their copies",
                            performed_by=request.user
                        )

                    closed_docs.append(document.id)

                # For sequential workflow
                else:
                    # Mark this recipient's copy as closed
                    recipient_link.status = 'CLOSED'
                    recipient_link.is_incoming = False  # Set is_incoming to False so it appears in allrec
                    recipient_link.save()

                    action_msg = f"Document marked as closed by {request.user.get_full_name() or request.user.username} (Sequential workflow - Step {recipient_link.sequence + 1})"
                    DocumentAction.objects.create(
                        document=document,
                        action=action_msg,
                        performed_by=request.user
                    )

                    # Get the next recipient in sequence
                    next_recipient = document.recipients.filter(
                        sequence__gt=recipient_link.sequence,
                        status='PENDING',
                        is_received=False
                    ).order_by('sequence').first()

                    if next_recipient:
                        # Keep document status as IN_PROGRESS - workflow is still ongoing
                        if document.status != 'IN_PROGRESS':
                            document.status = 'IN_PROGRESS'
                            document.save()

                        # Make sure the next recipient is properly activated
                        action_msg = f"Document ready for next recipient: {next_recipient.user.get_full_name() or next_recipient.user.username} (Step {next_recipient.sequence + 1})"
                        DocumentAction.objects.create(
                            document=document,
                            action=action_msg,
                            performed_by=request.user
                        )

                        # Create notification for next recipient with correct link
                        notification_link = get_document_notification_link(document, next_recipient.user)
                        Notification.objects.create(
                            user=next_recipient.user,
                            notification_type='document',
                            title='Document Ready for Review',
                            message=f"Document {document.title} is now ready for your review (Sequential Workflow - Step {next_recipient.sequence + 1})",
                            link=notification_link
                        )
                    else:
                        # No next recipient, this was the last in sequence
                        document.status = 'CLOSED'
                        document.save()

                        DocumentAction.objects.create(
                            document=document,
                            action="Document workflow completed - all recipients in sequence have closed their copies",
                            performed_by=request.user
                        )

                    closed_docs.append(document.id)

            # Path B: creator ends Parallel/Sequential (or Collaborative without a My Docs row).
            # Outgoing / Create Record use this so creators are not stuck when they are not
            # an assignee on Parallel/Sequential workflows.
            creator_docs = Document.objects.filter(
                id__in=document_ids,
                created_by=request.user,
            ).exclude(status='CLOSED')

            for document in creator_docs:
                document.refresh_from_db()
                if document.status == 'CLOSED':
                    if document.id not in closed_docs:
                        closed_docs.append(document.id)
                    continue

                # Collaborative creators with a received row already document-close in Path A.
                if document.workflow_type == 'COLLABORATIVE' and document.id in closed_docs:
                    continue

                DocumentRecipient.objects.filter(
                    document=document,
                    status='PENDING',
                ).update(status='CLOSED', is_incoming=False)

                document.status = 'CLOSED'
                document.save(update_fields=['status'])

                DocumentAction.objects.create(
                    document=document,
                    action=(
                        f"Document workflow closed by creator "
                        f"{request.user.get_full_name() or request.user.username}"
                    ),
                    performed_by=request.user,
                )
                if document.id not in closed_docs:
                    closed_docs.append(document.id)

            if not closed_docs:
                return JsonResponse({
                    'status': 'error',
                    'message': 'No valid documents found to close.'
                }, status=400)

            # Force a refresh of any cached recipient data
            DocumentRecipient.objects.filter(document_id__in=closed_docs).update(updated_at=timezone.now())

            return JsonResponse({
                'status': 'success',
                'message': f'Successfully processed {len(closed_docs)} document(s)',
                'closed_documents': closed_docs
            })
        except Exception as e:
            return JsonResponse({
                'status': 'error',
                'message': str(e)
            }, status=400)

    return JsonResponse({
        'status': 'error',
        'message': 'Invalid request method'
    }, status=400)


@login_required
def scan_qr_view(request):
    """Camera or file-based QR scanner; opens decoded in-app links safely."""
    return render(request, 'scan_qr.html')


def qr_document_resolve(request, tracking_number):
    """
    Landing URL encoded in PDF QR codes (works as ?next= after login).

    If the viewer is an assigned recipient who has not received yet, mark received
    (same rules as Incoming Receive) and send them to My Documents.

    If they already received (or are creator / other recipient with access), open
    the document detail view when possible.
    """
    try:
        document = Document.objects.get(tracking_number=tracking_number)
    except Document.DoesNotExist:
        messages.error(request, 'No document matches this QR code.')
        if request.user.is_authenticated:
            return redirect('incoming')
        return redirect(f"{reverse('login')}?next={quote(request.get_full_path(), safe='/')}")

    if not request.user.is_authenticated:
        return redirect(f"{reverse('login')}?next={quote(request.get_full_path(), safe='/')}")

    recipient_link = DocumentRecipient.objects.filter(
        document=document,
        user=request.user,
    ).select_related('document').first()

    if recipient_link:
        if recipient_link.is_received:
            return redirect('document_detail', document_id=document.id)
        ok, payload = receive_documents_for_trackings(request.user, [tracking_number])
        if ok:
            messages.success(
                request,
                'Document received. You can find it under My Documents.',
            )
            return redirect('mydoc')
        messages.warning(
            request,
            f'Could not mark as received from QR: {payload} Opening the document instead.',
        )
        return redirect('document_detail', document_id=document.id)

    if document.created_by_id == request.user.id:
        return redirect('document_detail', document_id=document.id)

    messages.warning(request, 'You do not have access to this document.')
    return redirect('incoming')

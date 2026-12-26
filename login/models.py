from django.db import models
from django.contrib.auth.models import User
from datetime import datetime, timedelta
from django.utils import timezone
from django.db.models import Q

# Create your models here.

class Profile(models.Model):
    DOCUMENTS_LAYOUT_CHOICES = [
        ('table', 'Table'),
        ('card', 'Cards'),
    ]
    THEME_CHOICES = [
        ('light', 'Light'),
        ('dark', 'Dark'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    department = models.CharField(max_length=100)
    role = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    profile_image = models.ImageField(upload_to='profile_images/', null=True, blank=True)
    signature_image = models.ImageField(
        upload_to='signatures/',
        null=True,
        blank=True,
        help_text='Saved signature image for PDF signing',
    )
    documents_layout = models.CharField(
        max_length=10,
        choices=DOCUMENTS_LAYOUT_CHOICES,
        default='table',
        help_text='Preferred documents list layout',
    )
    theme = models.CharField(
        max_length=10,
        choices=THEME_CHOICES,
        default='light',
        help_text='Preferred color theme',
    )
    must_change_password = models.BooleanField(
        default=False,
        help_text='Show a password reset reminder',
    )

    def __str__(self):
        return f"{self.user.username}'s profile"

class Document(models.Model):
    DOCUMENT_TYPES = [
        ('MEMO', 'Memorandum (Memo)'),
        ('OFFICIAL_LETTER', 'Official Letter'),
        ('ENDORSEMENT_LETTER', 'Endorsement Letter'),
        ('NOTICE', 'Notice'),
        ('MINUTES', 'Minutes of Meeting'),
        ('RESOLUTION', 'Resolution'),
        ('ADMIN_ORDER', 'Administrative Order'),
        ('ADVISORY', 'Advisory'),
        ('SYLLABUS', 'Syllabus'),
        ('MODULE', 'Module'),
        ('LESSON_PLAN', 'Lesson Plan'),
        ('CURRICULUM_GUIDE', 'Curriculum Guide'),
        ('STUDENT_HANDBOOK', 'Student Handbook'),
        ('FACULTY_MANUAL', 'Faculty Manual'),
        ('ACADEMIC_CALENDAR', 'Academic Calendar'),
        ('CLASS_RECORD', 'Class Record'),
        ('APPOINTMENT_LETTER', 'Appointment Letter'),
        ('LEAVE_APPLICATION', 'Leave Application Form'),
        ('TRAVEL_ORDER', 'Travel Order'),
        ('TRAINING_CERTIFICATE', 'Training Certificate'),
        ('ATTENDANCE_REPORT', 'Attendance Report'),
        ('PAYROLL_SHEET', 'Payroll Sheet'),
        ('PURCHASE_REQUEST', 'Purchase Request (PR)'),
        ('PURCHASE_ORDER', 'Purchase Order (PO)'),
        ('RFQ', 'Request for Quotation (RFQ)'),
        ('VOUCHER', 'Voucher'),
        ('RECEIPT', 'Receipt / Official Receipt'),
        ('BUDGET_PROPOSAL', 'Budget Proposal'),
        ('LIQUIDATION_REPORT', 'Liquidation Report'),
        ('INVENTORY_REPORT', 'Inventory Report'),
        ('MOA', 'Memorandum of Agreement (MOA)'),
        ('MOU', 'Memorandum of Understanding (MOU)'),
        ('CONTRACT_SERVICE', 'Contract of Service'),
        ('NDA', 'Non-Disclosure Agreement (NDA)'),
        ('CONSENT_FORM', 'Consent Form'),
        ('INCIDENT_REPORT', 'Incident Report'),
        ('DISCIPLINARY_FORM', 'Disciplinary Action Form'),
        ('AFFIDAVIT', 'Affidavit / Certification'),
        ('PERMIT', 'Permit / License'),
        ('STRATEGIC_PLAN', 'Strategic Plan'),
        ('OPERATIONAL_PLAN', 'Operational Plan'),
        ('ANNUAL_REPORT', 'Annual Report'),
        ('SAR', 'Self-Assessment Report (SAR)'),
        ('QA_REPORT', 'Quality Assurance Report'),
        ('PROJECT_PROPOSAL', 'Project Proposal / Feasibility Study'),
        ('MONITORING_EVAL', 'Monitoring and Evaluation Report'),
        ('OTHER', 'Other (Custom)'),
    ]

    PRIORITY_CHOICES = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
    ]

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('IN_PROGRESS', 'In Progress'),
        # COMPLETED is legacy for documents (tasks still use it). Document lifecycle ends at CLOSED.
        ('COMPLETED', 'Completed'),
        ('CLOSED', 'Closed'),
    ]

    WORKFLOW_TYPES = [
        ('PARALLEL', 'Parallel Approval (Multiple Recipients)'),
        ('SEQUENTIAL', 'Sequential Approval (Chain)'),
        ('COLLABORATIVE', 'Collaborative Review (Creator Closes)'),
    ]

    # Basic Information
    tracking_number = models.CharField(max_length=50, unique=True)
    title = models.CharField(max_length=200)
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPES)
    custom_document_type = models.CharField(max_length=100, blank=True, help_text="Custom document type if 'Other' is selected")
    description = models.TextField(blank=True)
    remarks = models.TextField(blank=True)

    # Document Flow
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_documents')
    created_at = models.DateTimeField()  # Allow manual setting of date for incoming documents
    deadline = models.DateTimeField(null=True, blank=True)

    # Status and Priority
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='MEDIUM')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')

    # Document Type Specific
    is_incoming = models.BooleanField(default=False)  # True for incoming, False for outgoing
    origin = models.CharField(max_length=100, blank=True)  # For incoming documents
    origin_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='originated_documents')  # Store reference to origin user
    forwarded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='forwarded_documents')

    # Workflow Configuration
    workflow_type = models.CharField(max_length=20, choices=WORKFLOW_TYPES, default='PARALLEL')

    # File Upload
    # File storage - uses DEFAULT_FILE_STORAGE from settings automatically
    # In Django, when storage=None (or not specified), it uses DEFAULT_FILE_STORAGE
    file = models.FileField(
        upload_to='documents/%Y/%m/%d/',
        null=True,
        blank=True
    )
    file_name = models.CharField(max_length=255, blank=True)

    qr_embedded = models.BooleanField(default=False)
    qr_placement = models.CharField(max_length=20, blank=True, default='')

    def calculate_dynamic_priority(self):
        """Calculate dynamic priority based on deadline proximity and other factors"""
        if not self.deadline:
            return self.priority  # Return current priority if no deadline

        now = timezone.now()
        time_until_deadline = self.deadline - now

        # Get total days until deadline
        days_until_deadline = time_until_deadline.total_seconds() / (24 * 3600)

        # Base urgency score (higher = more urgent)
        urgency_score = 0

        # Deadline-based urgency (exponential urgency as deadline approaches)
        if days_until_deadline <= 0:
            urgency_score += 100  # Overdue - highest urgency
        elif days_until_deadline <= 1:
            urgency_score += 80   # Due within 1 day
        elif days_until_deadline <= 3:
            urgency_score += 60   # Due within 3 days
        elif days_until_deadline <= 7:
            urgency_score += 40   # Due within 1 week
        elif days_until_deadline <= 14:
            urgency_score += 20   # Due within 2 weeks
        elif days_until_deadline <= 30:
            urgency_score += 10   # Due within 1 month

        # Add base priority weight
        priority_weights = {'LOW': 5, 'MEDIUM': 10, 'HIGH': 20}
        urgency_score += priority_weights.get(self.priority, 10)

        # Add workflow complexity weight
        if self.workflow_type == 'SEQUENTIAL':
            urgency_score += 5  # Sequential workflows need more time
        elif self.workflow_type == 'COLLABORATIVE':
            urgency_score += 3  # Collaborative workflows are moderately complex

        # Calculate relative urgency compared to other documents
        relative_urgency = self.get_relative_urgency_rank()
        urgency_score += relative_urgency

        # Convert urgency score to priority level
        if urgency_score >= 80:
            return 'HIGH'
        elif urgency_score >= 40:
            return 'MEDIUM'
        else:
            return 'LOW'

    def get_relative_urgency_rank(self):
        """Get urgency rank relative to other active documents"""
        if not self.deadline:
            return 0

        # Get all active documents with deadlines
        active_documents = Document.objects.filter(
            status__in=['PENDING', 'IN_PROGRESS'],
            deadline__isnull=False
        ).exclude(id=self.id)

        if not active_documents.exists():
            return 0

        # Count how many documents have later deadlines (less urgent)
        later_deadline_count = active_documents.filter(
            deadline__gt=self.deadline
        ).count()

        total_count = active_documents.count()

        if total_count == 0:
            return 0

        # Return relative urgency (0-20 scale)
        relative_urgency = int((later_deadline_count / total_count) * 20)
        return relative_urgency

    def get_priority_info(self):
        """Get comprehensive priority information for display"""
        dynamic_priority = self.calculate_dynamic_priority()
        original_priority = self.priority
        deadline_status = self.get_deadline_status()

        # Override priority if overdue
        display_priority = dynamic_priority
        if deadline_status['status'] == 'overdue':
            display_priority = 'OVERDUE'

        return {
            'current': display_priority,
            'original': original_priority,
            'is_adjusted': display_priority != original_priority or dynamic_priority != original_priority,
            'deadline_status': deadline_status,
            'urgency_level': deadline_status['urgency'],
            'days_until_deadline': deadline_status['days'],
            'is_overdue': deadline_status['status'] == 'overdue'
        }

    def get_deadline_status(self):
        """Get deadline status information"""
        if not self.deadline:
            return {'status': 'no_deadline', 'days': None, 'urgency': 'normal'}

        now = timezone.now()
        time_until_deadline = self.deadline - now
        days_until_deadline = time_until_deadline.total_seconds() / (24 * 3600)

        if days_until_deadline <= 0:
            return {'status': 'overdue', 'days': abs(int(days_until_deadline)), 'urgency': 'critical'}
        elif days_until_deadline <= 1:
            return {'status': 'due_today', 'days': int(days_until_deadline), 'urgency': 'high'}
        elif days_until_deadline <= 3:
            return {'status': 'due_soon', 'days': int(days_until_deadline), 'urgency': 'medium'}
        elif days_until_deadline <= 7:
            return {'status': 'due_this_week', 'days': int(days_until_deadline), 'urgency': 'low'}
        else:
            return {'status': 'future', 'days': int(days_until_deadline), 'urgency': 'normal'}

    def __str__(self):
        return f"{self.tracking_number} - {self.title}"

    def save(self, *args, **kwargs):
        # Save original filename if file is uploaded
        if self.file and not self.file_name:
            self.file_name = self.file.name
        super().save(*args, **kwargs)

    def get_current_recipient(self):
        """Get the current active recipient in a sequential workflow"""
        if self.workflow_type == 'SEQUENTIAL':
            # First, check if any recipient has received but not closed the document
            active_recipient = self.recipients.filter(
                status='PENDING',
                is_received=True
            ).order_by('sequence').first()

            # If someone has received but not closed, they are the active recipient
            # and no one else should see the document
            if active_recipient:
                return active_recipient  # Return the active recipient instead of None

            # If no one has received but not closed, find the next recipient in sequence
            # who hasn't received the document yet
            current = self.recipients.filter(
                status='PENDING',
                is_received=False
            ).order_by('sequence').first()


            # If no current recipient is found with is_received=False, check if we need to activate the next one
            if not current:

                # Find the last recipient who closed their copy
                last_closed = self.recipients.filter(
                    status='CLOSED'
                ).order_by('-sequence').first()

                if last_closed:

                    # Find the next recipient who should be activated
                    next_recipient = self.recipients.filter(
                        sequence__gt=last_closed.sequence,
                        status='PENDING',
                        is_received=False
                    ).order_by('sequence').first()

                    if next_recipient:
                        return next_recipient

            return current
        return None

    def get_next_recipient(self):
        """Get the next recipient in line for a sequential workflow"""
        if self.workflow_type == 'SEQUENTIAL':
            # Get the current recipient's sequence number
            current = self.recipients.filter(
                is_received=False,
                status='PENDING'
            ).order_by('sequence').first()

            if current:
                # Find the next recipient with a higher sequence number who hasn't closed their copy
                next_recipient = self.recipients.filter(
                    sequence__gt=current.sequence,
                    status='PENDING'
                ).order_by('sequence').first()

                return next_recipient
            else:
                # If there's no current recipient with is_received=False,
                # find the last recipient who received the document
                last_received = self.recipients.filter(
                    is_received=True,
                    status='PENDING'
                ).order_by('-sequence').first()

                if last_received:
                    # Find the next recipient after the last received one
                    next_recipient = self.recipients.filter(
                        sequence__gt=last_received.sequence,
                        status='PENDING'
                    ).order_by('sequence').first()

                    return next_recipient

        return None

class DocumentRecipient(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='recipients')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_documents')
    status = models.CharField(max_length=20, choices=Document.STATUS_CHOICES, default='PENDING')
    remarks = models.TextField(blank=True)
    is_incoming = models.BooleanField(default=True)  # True if document is incoming to the system
    is_received = models.BooleanField(default=False)  # True if user has received the document
    deadline = models.DateTimeField(null=True, blank=True)
    forwarded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='recipient_forwarded_documents')
    sequence = models.PositiveIntegerField(default=0)  # Order in the approval chain
    updated_at = models.DateTimeField(auto_now=True)  # Add this field to track updates

    class Meta:
        unique_together = ('document', 'user')
        ordering = ['sequence']  # Default ordering by sequence

    def __str__(self):
        return f"{self.document.tracking_number} to {self.user.get_full_name() or self.user.username}"

    def can_act(self):
        """Check if this recipient can take action on the document"""
        if self.document.workflow_type == 'PARALLEL':
            return True
        elif self.document.workflow_type == 'COLLABORATIVE':
            # For collaborative workflow:
            # - Any recipient can act on the document (receive, add comments)
            # - Only the creator can close the document
            if self.status == 'CLOSED':
                # Document is already closed by this recipient
                return False
            elif self.document.status == 'CLOSED':
                # Document is already closed at document level
                return False
            else:
                # Check if trying to close the document
                # This is handled in the view, not here
                return True
        else:
            # For sequential workflow, only the current recipient can act
            current = self.document.get_current_recipient()
            return current and current.id == self.id

class DocumentAction(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='actions')
    action = models.TextField()
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.document.tracking_number} - {self.action[:30]}"

class Notification(models.Model):
    NOTIFICATION_TYPES = (
        ('task', 'Task'),
        ('document', 'Document'),
        ('reminder', 'Reminder'),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=20, choices=NOTIFICATION_TYPES)
    title = models.CharField(max_length=255)
    message = models.TextField()
    link = models.CharField(max_length=255, blank=True)  # URL to redirect to when clicked
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.notification_type}: {self.title}"

class Task(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('IN_PROGRESS', 'In Progress'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    PRIORITY_CHOICES = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('URGENT', 'Urgent'),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='MEDIUM')
    progress = models.IntegerField(default=0, help_text='Progress percentage (0-100)')
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_tasks')
    created_at = models.DateTimeField(auto_now_add=True)
    deadline = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.title

class TaskAssignment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='assignments')
    assigned_to = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assigned_tasks')
    assigned_at = models.DateTimeField(auto_now_add=True)
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('task', 'assigned_to')

    def __str__(self):
        return f"{self.task.title} assigned to {self.assigned_to.get_full_name() or self.assigned_to.username}"

class TaskNote(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='notes')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='task_notes')
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Note on {self.task.title} by {self.user.get_full_name() or self.user.username}"

from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from login.models import Document, Task, Notification, TaskAssignment, DocumentRecipient
from django.db.models import Q

class Command(BaseCommand):
    help = 'Sends reminder notifications for documents and tasks that are nearing their deadline'
    
    def handle(self, *args, **options):
        today = timezone.now()
        tomorrow = today + timedelta(days=1)
        three_days = today + timedelta(days=3)
        
        self.stdout.write(f"Checking for deadlines between {today} and {three_days}")
        
        # Send reminders for documents
        self.send_document_reminders(today, tomorrow, three_days)
        
        # Send reminders for tasks
        self.send_task_reminders(today, tomorrow, three_days)
        
        self.stdout.write(self.style.SUCCESS('Successfully sent deadline reminders'))
    
    def send_document_reminders(self, today, tomorrow, three_days):
        # Find documents with approaching deadlines that aren't closed
        approaching_documents = Document.objects.filter(
            deadline__isnull=False,
            deadline__gt=today,
            deadline__lte=three_days,
            status__in=['PENDING', 'IN_PROGRESS']
        )
        
        count = 0
        
        for document in approaching_documents:
            # Get all recipients for this document
            recipients = DocumentRecipient.objects.filter(
                document__tracking_number=document.tracking_number,
                status__in=['PENDING', 'IN_PROGRESS']
            )
            
            for recipient in recipients:
                # Calculate time until deadline
                time_until = document.deadline - today
                hours_until = time_until.total_seconds() / 3600
                
                # Determine urgency based on hours
                if hours_until <= 1:
                    urgency = "within the hour"
                elif hours_until <= 24:
                    urgency = "today"
                else:
                    days_until = int(hours_until / 24)
                    urgency = f"in {days_until} days"
                
                # Check if a reminder has already been sent in the last hour
                existing_reminder = Notification.objects.filter(
                    user=recipient.user,
                    notification_type='reminder',
                    title__startswith=f"Deadline Reminder: {document.title}",
                    created_at__gte=today - timedelta(hours=1)
                ).exists()
                
                if not existing_reminder:
                    # Create reminder notification
                    Notification.objects.create(
                        user=recipient.user,
                        notification_type='reminder',
                        title=f"Deadline Reminder: {document.title}",
                        message=f"This document is due {urgency} ({document.deadline.strftime('%b %d, %Y %I:%M %p')}). Priority: {document.get_priority_display()}",
                        link='/'  # Redirect to incoming documents page
                    )
                    count += 1
        
        self.stdout.write(f"Sent {count} document deadline reminders")
    
    def send_task_reminders(self, today, tomorrow, three_days):
        # Find tasks with approaching deadlines that aren't completed or cancelled
        approaching_tasks = Task.objects.filter(
            deadline__isnull=False,
            deadline__gt=today,
            deadline__lte=three_days,
            status__in=['PENDING', 'IN_PROGRESS']
        )
        
        count = 0
        
        for task in approaching_tasks:
            # Get all assignments for this task
            assignments = TaskAssignment.objects.filter(
                task=task,
                completed=False
            )
            
            for assignment in assignments:
                # Calculate time until deadline
                time_until = task.deadline - today
                hours_until = time_until.total_seconds() / 3600
                
                # Determine urgency based on hours
                if hours_until <= 1:
                    urgency = "within the hour"
                elif hours_until <= 24:
                    urgency = "today"
                else:
                    days_until = int(hours_until / 24)
                    urgency = f"in {days_until} days"
                
                # Check if a reminder has already been sent in the last hour
                existing_reminder = Notification.objects.filter(
                    user=assignment.assigned_to,
                    notification_type='reminder',
                    title__startswith=f"Task Deadline: {task.title}",
                    created_at__gte=today - timedelta(hours=1)
                ).exists()
                
                if not existing_reminder:
                    # Create reminder notification
                    Notification.objects.create(
                        user=assignment.assigned_to,
                        notification_type='reminder',
                        title=f"Task Deadline: {task.title}",
                        message=f"This task is due {urgency} ({task.deadline.strftime('%b %d, %Y %I:%M %p')}). Priority: {task.get_priority_display()}",
                        link='/tasks/'
                    )
                    count += 1
        
        self.stdout.write(f"Sent {count} task deadline reminders") 
from django.core.management.base import BaseCommand
from django.utils import timezone
from login.models import Document


class Command(BaseCommand):
    help = 'Update document priorities based on deadline proximity and relative urgency'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be updated without making changes',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        
        # Get all active documents with deadlines
        active_documents = Document.objects.filter(
            status__in=['PENDING', 'IN_PROGRESS'],
            deadline__isnull=False
        )
        
        updated_count = 0
        
        self.stdout.write(f"Processing {active_documents.count()} active documents...")
        
        for document in active_documents:
            original_priority = document.priority
            dynamic_priority = document.calculate_dynamic_priority()
            deadline_status = document.get_deadline_status()
            
            if dynamic_priority != original_priority:
                if not dry_run:
                    document.priority = dynamic_priority
                    document.save(update_fields=['priority'])
                
                updated_count += 1
                
                self.stdout.write(
                    self.style.SUCCESS(
                        f"{'[DRY RUN] ' if dry_run else ''}Updated {document.tracking_number}: "
                        f"{original_priority} → {dynamic_priority} "
                        f"(Deadline: {deadline_status['status']}, "
                        f"Days: {deadline_status['days']})"
                    )
                )
            else:
                self.stdout.write(
                    f"No change needed for {document.tracking_number}: "
                    f"Priority remains {original_priority} "
                    f"(Deadline: {deadline_status['status']})"
                )
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    f"DRY RUN: Would update {updated_count} documents"
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Successfully updated {updated_count} document priorities"
                )
            )

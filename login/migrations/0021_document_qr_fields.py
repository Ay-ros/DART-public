# Generated manually for QR metadata on documents

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('login', '0020_task_progress'),
    ]

    operations = [
        migrations.AddField(
            model_name='document',
            name='qr_embedded',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='document',
            name='qr_placement',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
    ]

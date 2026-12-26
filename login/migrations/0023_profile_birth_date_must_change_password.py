# Generated manually for birth_date + must_change_password

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('login', '0022_profile_documents_layout'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='birth_date',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='profile',
            name='must_change_password',
            field=models.BooleanField(
                default=False,
                help_text='Show a password reset reminder',
            ),
        ),
    ]

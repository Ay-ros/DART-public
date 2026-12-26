# Generated manually for profile theme preference

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('login', '0023_profile_birth_date_must_change_password'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='theme',
            field=models.CharField(
                choices=[('light', 'Light'), ('dark', 'Dark')],
                default='light',
                help_text='Preferred color theme',
                max_length=10,
            ),
        ),
    ]

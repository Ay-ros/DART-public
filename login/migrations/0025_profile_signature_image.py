# Generated manually for Profile.signature_image

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('login', '0024_profile_theme'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='signature_image',
            field=models.ImageField(
                blank=True,
                help_text='Saved signature image for PDF signing',
                null=True,
                upload_to='signatures/',
            ),
        ),
    ]

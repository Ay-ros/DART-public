import csv
import io
from datetime import datetime

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm, UserChangeForm
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.urls import path
from django.utils.html import format_html

from django.core.exceptions import PermissionDenied
from django.db import transaction
from .models import Profile, Task, TaskAssignment, TaskNote


def _parse_birth_date(value):
    """Accept YYYY-MM-DD, MM/DD/YYYY, or DD-MM-YYYY style values."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y', '%m-%d-%Y', '%d-%m-%Y', '%b-%d-%Y', '%B-%d-%Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise forms.ValidationError(f'Unrecognized birth date: {raw}')


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    verbose_name_plural = 'Profile'
    fk_name = 'user'
    fields = (
        'middle_name',
        'birth_date',
        'department',
        'role',
        'documents_layout',
        'theme',
        'must_change_password',
        'profile_image',
    )


class CustomUserCreationForm(UserCreationForm):
    birth_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    middle_name = forms.CharField(required=False, max_length=100)
    department = forms.CharField(required=True, max_length=100)
    role = forms.CharField(required=True, max_length=100)
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email', 'first_name', 'last_name')

class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User


class CsvImportForm(forms.Form):
    csv_file = forms.FileField(
        label='CSV file',
        help_text=(
            'Columns: username, email, first_name, middle_name, last_name, '
            'department, role and optional birth_date. Set passwords separately in admin.'
        ),
    )


class CustomUserAdmin(UserAdmin):
    add_form = CustomUserCreationForm
    form = CustomUserChangeForm
    inlines = (ProfileInline,)
    list_display = (
        'username',
        'email',
        'first_name',
        'get_middle_name',
        'last_name',
        'get_birth_date',
        'get_department',
        'get_role',
        'get_must_change',
        'get_profile_image',
        'is_staff',
    )
    list_select_related = ('profile',)
    search_fields = (
        'username',
        'first_name',
        'last_name',
        'email',
        'profile__department',
        'profile__role',
        'profile__middle_name',
    )
    ordering = ('username',)
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': (
                'username',
                'email',
                'first_name',
                'middle_name',
                'last_name',
                'department',
                'role',
                'birth_date',
                'password1',
                'password2',
            ),
        }),
    )
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            fields = ('middle_name', 'department', 'role', 'birth_date')
            Profile.objects.update_or_create(
                user=obj, defaults={f: form.cleaned_data.get(f) for f in fields}
            )

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                'import-csv/',
                self.admin_site.admin_view(self.import_csv_view),
                name='auth_user_import_csv',
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['import_csv_url'] = 'import-csv/'
        return super().changelist_view(request, extra_context=extra_context)

    def import_csv_view(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        if request.method == 'POST':
            form = CsvImportForm(request.POST, request.FILES)
            if form.is_valid():
                created, updated, errors = self._import_users_csv(form.cleaned_data['csv_file'])
                if created:
                    messages.success(request, f'Created {created} user(s).')
                if updated:
                    messages.info(request, f'Updated {updated} existing user(s).')
                for err in errors[:30]:
                    messages.error(request, err)
                if len(errors) > 30:
                    messages.error(request, f'…and {len(errors) - 30} more error(s).')
                return redirect('..')
        else:
            form = CsvImportForm()

        context = {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'form': form,
            'title': 'Import users from CSV',
            'sample_headers': (
                'username,email,first_name,middle_name,last_name,'
                'department,role,birth_date'
            ),
            'sample_row': (
                'jdoe,jdoe@example.com,Jane,,Doe,Registrar,Staff,2005-05-20'
            ),
        }
        return render(request, 'admin/login/user_csv_import.html', context)

    def _import_users_csv(self, uploaded):
        created = updated = 0
        errors = []
        try:
            raw = uploaded.read()
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(raw))
        except Exception as e:
            return 0, 0, [f'Could not read CSV: {e}']

        if not reader.fieldnames:
            return 0, 0, ['CSV has no header row.']

        # Normalize headers
        field_map = {h.strip().lower().replace(' ', '_'): h for h in reader.fieldnames}

        if {'password', 'pass'} & field_map.keys():
            return 0, 0, ['Remove the password column and set passwords in admin.']

        def cell(row, *names):
            for name in names:
                key = field_map.get(name)
                if key is not None:
                    return (row.get(key) or '').strip()
            return ''

        for i, row in enumerate(reader, start=2):
            try:
                username = cell(row, 'username', 'user', 'user_name')
                email = cell(row, 'email', 'e-mail', 'mail')
                first_name = cell(row, 'first_name', 'firstname', 'first')
                middle_name = cell(row, 'middle_name', 'middlename', 'middle')
                last_name = cell(row, 'last_name', 'lastname', 'last')
                department = cell(row, 'department', 'dept')
                role = cell(row, 'role', 'position')
                birth_raw = cell(row, 'birth_date', 'birthdate', 'birthday', 'dob')

                if not username:
                    errors.append(f'Row {i}: username is required.')
                    continue
                if not email:
                    errors.append(f'Row {i}: email is required.')
                    continue
                if not department:
                    errors.append(f'Row {i}: department is required.')
                    continue
                if not role:
                    errors.append(f'Row {i}: role is required.')
                    continue

                birth_date = None
                if birth_raw:
                    try:
                        birth_date = _parse_birth_date(birth_raw)
                    except forms.ValidationError as e:
                        errors.append(f'Row {i}: {e.message}')
                        continue

                user = User.objects.filter(username__iexact=username).first()
                is_new = user is None
                if is_new:
                    user = User(username=username)
                user.email = email
                user.first_name = first_name
                user.last_name = last_name

                if is_new:
                    user.set_unusable_password()
                elif user.is_staff or user.is_superuser:
                    errors.append(f'Row {i}: edit staff accounts individually.')
                    continue
                with transaction.atomic():
                    user.save()
                    Profile.objects.update_or_create(
                        user=user,
                        defaults=dict(middle_name=middle_name, department=department,
                                      role=role, birth_date=birth_date),
                    )

                if is_new:
                    created += 1
                else:
                    updated += 1
            except Exception as e:
                errors.append(f'Row {i}: {e}')

        return created, updated, errors

    def get_middle_name(self, instance):
        return instance.profile.middle_name if hasattr(instance, 'profile') else ''
    get_middle_name.short_description = 'Middle Name'
    get_middle_name.admin_order_field = 'profile__middle_name'

    def get_birth_date(self, instance):
        return instance.profile.birth_date if hasattr(instance, 'profile') else None
    get_birth_date.short_description = 'Birth date'
    get_birth_date.admin_order_field = 'profile__birth_date'

    def get_department(self, instance):
        return instance.profile.department if hasattr(instance, 'profile') else ''
    get_department.short_description = 'Department'
    get_department.admin_order_field = 'profile__department'

    def get_role(self, instance):
        return instance.profile.role if hasattr(instance, 'profile') else ''
    get_role.short_description = 'Role'
    get_role.admin_order_field = 'profile__role'

    def get_must_change(self, instance):
        if hasattr(instance, 'profile') and instance.profile.must_change_password:
            return format_html('<span style="color:#c05600;font-weight:600;">Yes</span>')
        return 'No'
    get_must_change.short_description = 'Must reset PW'
    get_must_change.admin_order_field = 'profile__must_change_password'

    def get_profile_image(self, instance):
        if hasattr(instance, 'profile') and instance.profile.profile_image:
            return format_html(
                '<img src="{}" style="width: 30px; height: 30px; border-radius: 50%;" />',
                instance.profile.profile_image.url,
            )
        return format_html('<span>No Image</span>')
    get_profile_image.short_description = 'Profile Image'

    def get_inline_instances(self, request, obj=None):
        if not obj:
            return list()
        return super().get_inline_instances(request, obj)


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)
admin.site.register(Task)
admin.site.register(TaskAssignment)
admin.site.register(TaskNote)

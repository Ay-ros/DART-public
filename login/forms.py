from django import forms
from .models import Document, Profile
from django.contrib.auth.models import User
from django.contrib.auth.forms import PasswordChangeForm
from .validators import validate_uploaded_file

class UserModelMultipleChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        full_name = user.get_full_name() or user.username
        role = user.profile.role if hasattr(user, 'profile') and user.profile.role else 'No Role'
        dept = user.profile.department if hasattr(user, 'profile') and user.profile.department else 'No Department'
        return {
            'id': user.id,
            'name': full_name,
            'role': role,
            'dept': dept
        }

class UserModelChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        full_name = user.get_full_name() or user.username
        role = user.profile.role if hasattr(user, 'profile') and user.profile.role else 'No Role'
        dept = user.profile.department if hasattr(user, 'profile') and user.profile.department else 'No Department'
        return {
            'id': user.id,
            'name': full_name,
            'role': role,
            'dept': dept
        }

class OutgoingDocumentForm(forms.ModelForm):
    is_incoming = forms.BooleanField(required=False, widget=forms.HiddenInput())
    origin_user = UserModelChoiceField(
        queryset=User.objects.all(),
        required=False,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'data-placeholder': 'Search users by name, role, or department...'
        })
    )
    created_at = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={
        'class': 'form-control',
        'type': 'datetime-local'
    }))
    recipient_ids = UserModelMultipleChoiceField(
        queryset=User.objects.all(),
        required=False,  # Make it not required for incoming documents
        widget=forms.SelectMultiple(attrs={
            'class': 'form-control',
            'data-placeholder': 'Search users by name, role, or department...',
            'data-sortable': 'true'  # Enable drag-and-drop sorting for sequential workflow
        })
    )
    
    custom_document_type = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter custom document type',
            'id': 'id_custom_document_type',
            'style': 'display: none;'  # Hidden by default
        }),
        label='Custom Document Type'
    )
    
    class Meta:
        model = Document
        fields = ['title', 'document_type', 'custom_document_type', 'workflow_type', 'deadline', 'priority', 'remarks', 'file']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'document_type': forms.Select(attrs={'class': 'form-control', 'id': 'id_document_type'}),
            'workflow_type': forms.Select(attrs={'class': 'form-control'}),
            'deadline': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'priority': forms.Select(attrs={'class': 'form-control'}),
            'remarks': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'file': forms.FileInput(attrs={'class': 'custom-file-input'}),
        }

    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        
        # Set up user querysets
        users = User.objects.select_related('profile').exclude(id=request.user.id if request else None)
        self.fields['origin_user'].queryset = users
        self.fields['recipient_ids'].queryset = users
        
        # Make certain fields required based on document type
        is_incoming = False
        if 'data' in kwargs:
            is_incoming = kwargs['data'].get('is_incoming') == 'true'
        elif args and args[0]:
            is_incoming = args[0].get('is_incoming') == 'true'
            
        if is_incoming:
            self.fields['origin_user'].required = True
            self.fields['created_at'].required = True
            self.fields['recipient_ids'].required = False
            self.fields['workflow_type'].required = False
        else:
            self.fields['recipient_ids'].required = True
            self.fields['origin_user'].required = False
            self.fields['created_at'].required = False
            self.fields['workflow_type'].required = True
    
    def clean_file(self):
        """Validate uploaded file for security"""
        file = self.cleaned_data.get('file')
        if file:
            try:
                validate_uploaded_file(file)
            except forms.ValidationError as e:
                raise forms.ValidationError(str(e))
        return file
    
    def clean(self):
        cleaned_data = super().clean()
        document_type = cleaned_data.get('document_type')
        custom_document_type = cleaned_data.get('custom_document_type')
        
        # Require custom_document_type if document_type is 'OTHER'
        if document_type == 'OTHER' and not custom_document_type:
            raise forms.ValidationError({
                'custom_document_type': 'Please enter a custom document type.'
            })
        
        return cleaned_data
            
    def save(self, commit=True):
        document = super().save(commit=False)
        if self.cleaned_data.get('origin_user'):
            user = self.cleaned_data['origin_user']
            document.origin_user = user  # Store the actual user reference
            
            # Build origin string with proper line breaks
            name_parts = []
            name_parts.append(user.get_full_name())
            
            if hasattr(user, 'profile'):
                if user.profile.department:
                    name_parts.append(user.profile.department.strip())
                if user.profile.role:
                    name_parts.append(user.profile.role.strip())
            
            document.origin = '\n'.join(name_parts)
            
        if commit:
            document.save()
        return document

class ProfileForm(forms.ModelForm):
    profile_image = forms.ImageField(required=False, widget=forms.FileInput(attrs={
        'accept': 'image/*',
        'class': 'form-control-file'
    }))

    class Meta:
        model = Profile
        fields = ['profile_image']
        widgets = {
            'profile_image': forms.FileInput(attrs={'accept': 'image/*'})
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user and hasattr(user, 'profile'):
            # Don't set initial for file fields - Django handles this automatically
            pass
    
    def clean_profile_image(self):
        """Validate uploaded profile image for security"""
        file = self.cleaned_data.get('profile_image')
        if file:
            # Validate it's actually an image
            from PIL import Image
            try:
                img = Image.open(file)
                img.verify()
                file.seek(0)  # Reset file pointer after verification
                
                # Check file size (max 5MB for images)
                if file.size > 5 * 1024 * 1024:
                    raise forms.ValidationError('Image size exceeds maximum allowed size of 5MB.')
                
            except Exception:
                raise forms.ValidationError('Uploaded file is not a valid image.')
        return file

    def save(self, commit=True):
        profile = super().save(commit=False)
        
        # Check if a new file was uploaded
        if 'profile_image' in self.cleaned_data:
            uploaded_file = self.cleaned_data.get('profile_image')
            if uploaded_file:
                # Store reference to old file before assigning new one
                old_file = None
                if profile.pk and profile.profile_image:
                    old_file = profile.profile_image
                
                # Assign the new file
                profile.profile_image = uploaded_file
                
                # Save the profile
                if commit:
                    profile.save()
                    # Delete old file after new one is saved
                    if old_file:
                        try:
                            old_file.delete(save=False)
                        except:
                            pass  # Ignore errors if file doesn't exist
        elif commit:
            # No new file, but still save the profile instance
            profile.save()
        
        return profile

class CustomPasswordChangeForm(PasswordChangeForm):
    old_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter current password'
        }),
        label='Current Password'
    )
    new_password1 = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter new password'
        }),
        label='New Password'
    )
    new_password2 = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Confirm new password'
        }),
        label='Confirm New Password'
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add validation help text
        self.fields['new_password1'].help_text = (
            "Password must be at least 8 characters long and contain "
            "at least one letter and one number."
        )

    def clean_new_password1(self):
        password = self.cleaned_data.get('new_password1')
        if password:
            if len(password) < 8:
                raise forms.ValidationError('Password must be at least 8 characters long.')
            if not any(char.isalpha() for char in password):
                raise forms.ValidationError('Password must contain at least one letter.')
            if not any(char.isdigit() for char in password):
                raise forms.ValidationError('Password must contain at least one number.')
        return password
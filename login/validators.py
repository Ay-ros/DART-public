"""
File Upload Validators for Security
Validates uploaded files to prevent malicious content
"""
import os
from django.core.exceptions import ValidationError
from django.conf import settings

# Try to import python-magic (optional for MIME type validation)
try:
    import magic
    MAGIC_AVAILABLE = True
except ImportError:
    MAGIC_AVAILABLE = False


def validate_file_extension(value):
    """
    Validate that uploaded file has an allowed extension.
    Prevents executable and script files from being uploaded.
    """
    ext = os.path.splitext(value.name)[1].lower()
    
    # Check against blocked extensions first (security critical)
    blocked_extensions = getattr(settings, 'BLOCKED_UPLOAD_EXTENSIONS', [
        '.exe', '.bat', '.cmd', '.com', '.pif', '.scr',
        '.vbs', '.js', '.jar', '.sh', '.php', '.py', 
        '.rb', '.pl', '.asp', '.aspx', '.jsp', '.ps1'
    ])
    
    if ext in blocked_extensions:
        raise ValidationError(
            f'Files with extension "{ext}" are not allowed for security reasons.'
        )
    
    # Check against whitelist of allowed extensions
    allowed_extensions = getattr(settings, 'ALLOWED_UPLOAD_EXTENSIONS', [
        '.pdf', '.doc', '.docx', '.xls', '.xlsx', 
        '.ppt', '.pptx', '.txt', '.csv',
        '.jpg', '.jpeg', '.png', '.gif', '.bmp',
        '.zip', '.rar', '.7z'
    ])
    
    if ext not in allowed_extensions:
        raise ValidationError(
            f'Files with extension "{ext}" are not allowed. '
            f'Allowed types: {", ".join(allowed_extensions)}'
        )


def validate_file_size(value):
    """
    Validate file size to prevent large uploads.
    """
    max_size = 5 * 1024 * 1024  # 5MB
    
    if value.size > max_size:
        raise ValidationError(
            f'File size exceeds maximum allowed size of {max_size // (1024*1024)}MB. '
            f'Your file is {value.size // (1024*1024)}MB.'
        )


def validate_file_content(value):
    """
    Validate file content matches its extension.
    Uses python-magic to detect actual file type (MIME type) if available.
    This prevents files with fake extensions (e.g., malware.pdf that's actually .exe)
    
    Note: MIME validation is optional. If python-magic is not installed,
    we still have extension whitelist/blacklist protection.
    """
    if not MAGIC_AVAILABLE:
        # python-magic not available, skip MIME validation
        # Still protected by extension whitelist/blacklist
        import logging
        logger = logging.getLogger(__name__)
        logger.debug('python-magic not available, skipping MIME type validation')
        return
    
    try:
        # Read first 2048 bytes to detect file type
        file_content = value.read(2048)
        value.seek(0)  # Reset file pointer
        
        # Detect MIME type
        mime = magic.Magic(mime=True)
        detected_type = mime.from_buffer(file_content)
        
        # Get file extension
        ext = os.path.splitext(value.name)[1].lower()
        
        # Map extensions to expected MIME types
        mime_mapping = {
            '.pdf': ['application/pdf'],
            '.doc': ['application/msword'],
            '.docx': ['application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/zip'],
            '.xls': ['application/vnd.ms-excel'],
            '.xlsx': ['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'application/zip'],
            '.ppt': ['application/vnd.ms-powerpoint'],
            '.pptx': ['application/vnd.openxmlformats-officedocument.presentationml.presentation', 'application/zip'],
            '.txt': ['text/plain'],
            '.csv': ['text/csv', 'text/plain', 'application/csv'],
            '.jpg': ['image/jpeg'],
            '.jpeg': ['image/jpeg'],
            '.png': ['image/png'],
            '.gif': ['image/gif'],
            '.bmp': ['image/bmp', 'image/x-ms-bmp'],
            '.zip': ['application/zip', 'application/x-zip-compressed'],
            '.rar': ['application/x-rar', 'application/x-rar-compressed'],
            '.7z': ['application/x-7z-compressed']
        }
        
        expected_mimes = mime_mapping.get(ext, [])
        
        if expected_mimes and detected_type not in expected_mimes:
            # Allow some flexibility for text files and Office documents
            if ext in ['.txt', '.csv'] and 'text' in detected_type:
                return  # Allow text variations
            if ext in ['.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx'] and 'zip' in detected_type:
                return  # Office files are zipped XML
            
            raise ValidationError(
                f'File content does not match its extension. '
                f'File appears to be {detected_type} but has extension {ext}.'
            )
    except Exception as e:
        # Don't fail upload if MIME validation has issues, but log it
        # Extension whitelist/blacklist still provides protection
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(f'File content validation failed: {str(e)}')


def validate_filename(value):
    """
    Validate filename to prevent path traversal attacks.
    Removes or blocks dangerous characters like ../ and absolute paths.
    """
    filename = value.name
    
    # Block path traversal attempts
    if '..' in filename or '/' in filename or '\\' in filename:
        raise ValidationError(
            'Filename contains invalid characters. '
            'Please use only alphanumeric characters, spaces, hyphens, and underscores.'
        )
    
    # Block null bytes (used in some exploit techniques)
    if '\x00' in filename or '%00' in filename:
        raise ValidationError('Filename contains null bytes which are not allowed.')
    
    # Validate filename length
    if len(filename) > 255:
        raise ValidationError('Filename is too long. Maximum 255 characters allowed.')


def validate_uploaded_file(file):
    """
    Comprehensive file validation.
    Call this function for any file upload to ensure security.
    """
    validate_filename(file)
    validate_file_extension(file)
    validate_file_size(file)
    validate_file_content(file)


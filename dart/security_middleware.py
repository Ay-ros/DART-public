"""
Security Middleware for DART System
Adds comprehensive security headers to protect against common web vulnerabilities
"""


class SecurityHeadersMiddleware:
    """
    Middleware to add security headers to all responses.
    
    Fixes ZAP security scan issues:
    - Content Security Policy (CSP)
    - X-Content-Type-Options
    - X-Frame-Options
    - Referrer-Policy
    - Permissions-Policy
    - X-XSS-Protection (for older browsers)
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Allow same-origin framing for authenticated file/avatar previews (PDF iframe)
        allow_same_origin_frame = (
            '/file/' in request.path
            or request.path.rstrip('/').endswith('/avatar')
            or '/avatar/' in request.path
        )
        frame_ancestors = "'self'" if allow_same_origin_frame else "'none'"
        x_frame = 'SAMEORIGIN' if allow_same_origin_frame else 'DENY'
        
        # Content Security Policy (CSP)
        # Allows content from same origin, inline styles for Bootstrap compatibility
        # Restricts scripts to same origin and specific CDNs
        response['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://code.jquery.com https://cdn.jsdelivr.net https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://code.jquery.com https://cdn.jsdelivr.net https://fonts.googleapis.com; "
            "img-src 'self' data: https: blob:; "
            "font-src 'self' data: https://fonts.gstatic.com; "
            "connect-src 'self' blob:; "
            "frame-src 'self' blob: data:; "  # PDF/image previews load from same-origin file routes
            "object-src 'self' https: blob: data:; "
            "media-src 'self' https: blob: data:; "
            f"frame-ancestors {frame_ancestors}; "
            "base-uri 'self'; "
            "form-action 'self';"
        )
        
        # X-Content-Type-Options: Prevent MIME sniffing
        response['X-Content-Type-Options'] = 'nosniff'
        
        # X-Frame-Options: Prevent clickjacking (already in settings, but redundant is safe)
        response['X-Frame-Options'] = x_frame
        
        # Referrer-Policy: Control referrer information
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        
        # Permissions-Policy: Disable unused browser features
        response['Permissions-Policy'] = (
            'accelerometer=(), '
            'camera=(self), '
            'geolocation=(), '
            'gyroscope=(), '
            'magnetometer=(), '
            'microphone=(), '
            'payment=(), '
            'usb=()'
        )
        
        # X-XSS-Protection: Enable XSS filter for older browsers (IE, Safari)
        response['X-XSS-Protection'] = '1; mode=block'
        
        # Strict-Transport-Security: Force HTTPS (only if using HTTPS)
        # Note: HSTS is already configured in settings.py for production
        # This is a backup in case middleware runs before settings apply
        if request.is_secure():
            response['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains; preload'
        
        return response


class CORSSecurityMiddleware:
    """
    Middleware to handle CORS properly.
    Restricts cross-origin requests to prevent unauthorized access.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        
        # Only allow same-origin requests by default
        # If you need CORS, explicitly configure allowed origins
        origin = request.META.get('HTTP_ORIGIN', '')
        
        # For now, restrict to same origin only
        # If you need to allow specific domains, add them to CORS_ALLOWED_ORIGINS in settings
        if origin:
            # Check if origin matches current host
            allowed = origin.endswith(request.get_host())
            if not allowed:
                # Block cross-origin requests
                response['Access-Control-Allow-Origin'] = 'null'
        
        return response


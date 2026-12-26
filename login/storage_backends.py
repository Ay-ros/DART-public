"""
Private S3 storage — objects are not world-readable.
Clients must use authenticated app routes that stream files (/document/<id>/file/).
"""
from storages.backends.s3boto3 import S3Boto3Storage


class PrivateMediaStorage(S3Boto3Storage):
    """
    Private ACL storage. Do not expose .url to browsers for documents;
    use /document/<id>/file/ instead.
    """
    default_acl = 'private'
    file_overwrite = False
    querystring_auth = True
    querystring_expire = 300

    def _save(self, name, content):
        self.object_parameters = {
            'ACL': 'private',
            'CacheControl': 'private, no-cache, must-revalidate',
            'ContentDisposition': 'inline',
        }
        return super()._save(name, content)


# Backward-compatible alias (imports may still reference the old name)
PublicMediaStorage = PrivateMediaStorage

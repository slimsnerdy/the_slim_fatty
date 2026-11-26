from botocore.exceptions import ClientError
from storages.backends.s3 import S3ManifestStaticStorage


class StaticManifestStorage(S3ManifestStaticStorage):
    manifest_strict = False

    def read_manifest(self):
        try:
            return super().read_manifest()
        except ClientError as err:
            status = err.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status in (403, 404):
                return None
            raise

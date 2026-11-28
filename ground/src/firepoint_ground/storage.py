from __future__ import annotations

import asyncio
import hashlib

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from .settings import Settings


def content_key(prefix: str, data: bytes, ext: str) -> str:
    h = hashlib.sha256(data).hexdigest()
    return f"{prefix}/sha256/{h[:2]}/{h[2:4]}/{h}.{ext}"


class ObjectStore:
    def __init__(self, s: Settings):
        common = dict(
            region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key.get_secret_value(),
            aws_secret_access_key=s.s3_secret_key.get_secret_value(),
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 5, "mode": "adaptive"}),
        )
        self.bucket = s.s3_bucket
        self.ttl = s.presign_ttl_s
        self._s3 = boto3.client("s3", endpoint_url=s.s3_endpoint, **common)
        self._signer = boto3.client("s3", endpoint_url=s.s3_public_endpoint or s.s3_endpoint, **common)

    def ensure_bucket(self) -> None:
        try:
            self._s3.head_bucket(Bucket=self.bucket)
        except ClientError:
            self._s3.create_bucket(Bucket=self.bucket)

    def _exists(self, key: str) -> bool:
        try:
            self._s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def _put(self, key: str, data: bytes, content_type: str) -> None:
        if self._exists(key):
            return
        self._s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, CacheControl="public, max-age=31536000, immutable")

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        await asyncio.to_thread(self._put, key, data, content_type)
        return key

    async def put_content(self, prefix: str, data: bytes, ext: str, content_type: str) -> str:
        return await self.put(content_key(prefix, data, ext), data, content_type)

    def presign(self, key: str) -> str:
        return self._signer.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=self.ttl)

    async def ping(self) -> None:
        await asyncio.to_thread(self._s3.head_bucket, Bucket=self.bucket)

from __future__ import annotations

import ipaddress
import uuid
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://firepoint:firepoint@localhost:5432/firepoint"
    db_pool_min: int = 2
    db_pool_max: int = 20

    nats_url: str = "nats://localhost:4222"
    nats_stream: str = "FIREPOINT"
    nats_max_age_s: int = 7 * 24 * 3600

    s3_endpoint: str = "http://localhost:9000"
    s3_public_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = "firepoint"
    s3_access_key: SecretStr = SecretStr("firepoint")
    s3_secret_key: SecretStr = SecretStr("firepoint-secret")
    presign_ttl_s: int = 900

    operator_tokens: SecretStr = SecretStr("")
    public_read: bool = False

    public_origin: str = ""
    entra_authority: str = "https://login.microsoftonline.com"
    entra_tenant_id: str = ""
    entra_client_id: str = ""
    entra_client_secret: SecretStr = SecretStr("")
    entra_redirect_uri: str = ""
    entra_api_scope: str = ""
    entra_writer_role: str = "Operator"
    entra_reader_role: str = "Viewer"
    entra_external_tenants: str = ""
    entra_external_role: Literal["reader", "writer"] = "reader"
    session_ttl_s: int = Field(default=8 * 3600, ge=300, le=7 * 24 * 3600)
    session_idle_ttl_s: int = Field(default=3600, ge=60, le=7 * 24 * 3600)
    dev_insecure_cookies: bool = False
    entra_mock: bool = False

    max_batch_items: int = 500
    max_body_bytes: int = 8 * 1024 * 1024
    max_crop_bytes: int = 64_000

    fusion_window_days: int = 120
    fusion_site_radius_m: float = 2000.0
    mc_draws: int = 200
    mc_procs: int = 4
    mc_debounce_s: float = 2.0
    surface_res: int = 10

    log_level: str = "INFO"

    feed_s1_revisit_h: float = 144.0
    feed_s1_timeliness_h: float = 3.0
    feed_s2_revisit_h: float = 120.0
    feed_s2_timeliness_h: float = 8.0
    feed_s3_revisit_h: float = 24.0
    feed_s3_timeliness_h: float = 3.0

    live_stream_fps: float = Field(default=4.0, gt=0, le=15)
    live_max_viewers: int = Field(default=8, ge=1, le=100)
    live_idle_close_s: float = Field(default=30.0, gt=0, le=600)

    @field_validator("s3_public_endpoint", "public_origin", "entra_authority")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @property
    def entra_enabled(self) -> bool:
        return bool(self.entra_tenant_id and self.entra_client_id)

    @property
    def entra_any_tenant(self) -> bool:
        return self.entra_external_tenants.strip() == ANY_TENANT

    @property
    def entra_multi_tenant(self) -> bool:
        return bool(self.entra_external_tenants.strip())

    def external_tenant_ids(self) -> frozenset[uuid.UUID]:
        if self.entra_any_tenant:
            return frozenset()
        return frozenset(uuid.UUID(t.strip()) for t in self.entra_external_tenants.split(",") if t.strip())

    def tenant_allowed(self, tid: uuid.UUID) -> bool:
        if tid == PERSONAL_ACCOUNTS_TENANT:
            return False
        return tid == uuid.UUID(self.entra_tenant_id) or self.entra_any_tenant or tid in self.external_tenant_ids()

    @property
    def sign_in_enabled(self) -> bool:
        return self.entra_enabled or self.entra_mock

    @model_validator(mode="after")
    def _check_entra(self) -> Settings:
        if self.dev_insecure_cookies and not _is_plain_http_dev_host(self.public_origin):
            raise ValueError("FP_DEV_INSECURE_COOKIES is only allowed with FP_PUBLIC_ORIGIN=http://localhost[:port] or a private LAN IP")
        if self.entra_mock:
            if self.entra_enabled:
                raise ValueError("FP_ENTRA_MOCK cannot be combined with a real Entra tenant")
            if not self.dev_insecure_cookies:
                raise ValueError("FP_ENTRA_MOCK needs FP_DEV_INSECURE_COOKIES=true and FP_PUBLIC_ORIGIN=http://localhost[:port] or a private LAN IP")
        if not self.entra_enabled:
            if self.entra_tenant_id or self.entra_client_id:
                raise ValueError("set both FP_ENTRA_TENANT_ID and FP_ENTRA_CLIENT_ID, or neither")
            return self
        try:
            self.entra_tenant_id = str(uuid.UUID(self.entra_tenant_id))
        except ValueError as e:
            raise ValueError("FP_ENTRA_TENANT_ID must be the directory (tenant) GUID") from e
        missing = [
            name
            for name, value in (
                ("FP_ENTRA_CLIENT_SECRET", self.entra_client_secret.get_secret_value()),
                ("FP_ENTRA_REDIRECT_URI", self.entra_redirect_uri),
                ("FP_PUBLIC_ORIGIN", self.public_origin),
            )
            if not value
        ]
        if missing:
            raise ValueError(f"Entra sign-in needs {', '.join(missing)}")
        self.public_origin = self.public_origin.lower()
        if _origin_of(self.public_origin) != self.public_origin:
            raise ValueError("FP_PUBLIC_ORIGIN must be scheme://host[:port] with no path")
        if self.public_origin.endswith((":443", ":80")):
            raise ValueError("FP_PUBLIC_ORIGIN must omit the default port: browsers send Origin without it")
        if not self.public_origin.startswith("https://") and not self.dev_insecure_cookies:
            raise ValueError("FP_PUBLIC_ORIGIN must be https (or http://localhost or a private LAN IP with FP_DEV_INSECURE_COOKIES=true)")
        if _origin_of(self.entra_redirect_uri).lower() != self.public_origin:
            raise ValueError("FP_ENTRA_REDIRECT_URI must be on FP_PUBLIC_ORIGIN, or the login cookie never reaches the callback")
        if not self.entra_authority.startswith("https://"):
            raise ValueError("FP_ENTRA_AUTHORITY must be https")
        if _origin_of(self.entra_authority) != self.entra_authority:
            raise ValueError(
                "FP_ENTRA_AUTHORITY is the host only, e.g. https://login.microsoftonline.com; set FP_ENTRA_EXTERNAL_TENANTS for multi-tenant sign-in"
            )
        if self.entra_multi_tenant and not self.entra_any_tenant:
            try:
                tenants = self.external_tenant_ids()
            except ValueError as e:
                raise ValueError(f"FP_ENTRA_EXTERNAL_TENANTS must be {ANY_TENANT} or a comma-separated list of tenant GUIDs") from e
            if PERSONAL_ACCOUNTS_TENANT in tenants:
                raise ValueError("FP_ENTRA_EXTERNAL_TENANTS must not include the personal Microsoft accounts tenant")
        if self.session_idle_ttl_s > self.session_ttl_s:
            raise ValueError("FP_SESSION_IDLE_TTL_S must not exceed FP_SESSION_TTL_S")
        return self

    def operators(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pair in filter(None, (p.strip() for p in self.operator_tokens.get_secret_value().split(","))):
            name, _, token = pair.partition(":")
            if not name or len(token) < 16:
                raise ValueError("FP_OPERATOR_TOKENS entries must be name:token with a token of >= 16 chars")
            out[token] = name
        return out


ANY_TENANT = "*"
PERSONAL_ACCOUNTS_TENANT = uuid.UUID("9188040d-6c67-4c5b-b112-36a304b66dad")


def _origin_of(url: str) -> str:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def _is_plain_http_dev_host(origin: str) -> bool:
    parts = urlsplit(origin)
    if parts.scheme != "http" or parts.hostname is None:
        return False
    if parts.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(parts.hostname).is_private
    except ValueError:
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()

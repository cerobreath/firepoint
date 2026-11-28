from __future__ import annotations

from functools import lru_cache

from pydantic import SecretStr, field_validator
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

    @field_validator("s3_public_endpoint")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.rstrip("/")

    def operators(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pair in filter(None, (p.strip() for p in self.operator_tokens.get_secret_value().split(","))):
            name, _, token = pair.partition(":")
            if not name or len(token) < 16:
                raise ValueError("FP_OPERATOR_TOKENS entries must be name:token with a token of >= 16 chars")
            out[token] = name
        return out


@lru_cache
def get_settings() -> Settings:
    return Settings()

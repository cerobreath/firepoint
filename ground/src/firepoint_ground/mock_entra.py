from __future__ import annotations

import uuid
from urllib.parse import urlencode

from .entra import SIGN_OUT_PATH
from .sessions import READER, WRITER, OperatorIdentity

CALLBACK_PATH = "/api/v1/auth/callback"
MOCK_TENANT = uuid.UUID("00000000-0000-4000-8000-00000000f1e0")
MOCK_OPERATOR = OperatorIdentity(
    oid=uuid.UUID("00000000-0000-4000-8000-0000000000d0"),
    tenant_id=MOCK_TENANT,
    name="Demo Operator",
    email=None,
    roles=frozenset({READER, WRITER}),
)


class MockEntraClient:
    async def authorize_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        return f"{CALLBACK_PATH}?{urlencode({'code': 'mock', 'state': state})}"

    async def sign_in(self, *, code: str, code_verifier: str, nonce: str) -> OperatorIdentity:
        return MOCK_OPERATOR

    async def end_session_url(self) -> str:
        return SIGN_OUT_PATH

    async def aclose(self) -> None:
        return None

import hmac
import os
from hashlib import sha256
from typing import Optional

from fastapi import Header, HTTPException


def require_control_token(authorization: Optional[str] = Header(default=None)):
    configured = os.getenv("KG_CONTROL_TOKEN", "")
    if len(configured) < 32:
        raise HTTPException(status_code=503, detail="Dashboard control token is not configured")
    if not isinstance(authorization, str):
        raise HTTPException(status_code=401, detail="Dashboard control token required")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 4096:
        raise HTTPException(status_code=401, detail="Dashboard control token required")
    if not hmac.compare_digest(sha256(token.encode()).digest(), sha256(configured.encode()).digest()):
        raise HTTPException(status_code=401, detail="Dashboard control token invalid")

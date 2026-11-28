import hashlib
import hmac
import os
import re
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

__all__ = ["ReplayTokenConfigurationError", "read_replay_token", "require_replay_token"]

MAX_TOKEN_LENGTH = 512
_TOKEN_PATTERN = r"[A-Za-z0-9._~+/-]+=*"
_BEARER = re.compile(rf"Bearer +({_TOKEN_PATTERN})", re.IGNORECASE | re.ASCII)
_replay_scheme = HTTPBearer(
    scheme_name="ReplayBearer",
    description="Секрет демонстрационного эмулятора во внутренней сети Compose.",
    auto_error=False,
)


class ReplayTokenConfigurationError(RuntimeError):
    """The replay credential is missing or could not be loaded."""


def read_replay_token() -> str:
    """Read the shared demo credential without including it in diagnostics."""
    token = os.getenv("REPLAY_TOKEN")
    token_file = os.getenv("REPLAY_TOKEN_FILE")
    if (token is None) == (token_file is None):
        raise ReplayTokenConfigurationError("Set exactly one of REPLAY_TOKEN or REPLAY_TOKEN_FILE")

    if token_file is not None:
        try:
            with Path(token_file).open("rb") as stream:
                data = stream.read(MAX_TOKEN_LENGTH + 3)
            data = data.removesuffix(b"\r\n") if data.endswith(b"\r\n") else data.removesuffix(b"\n")
            token = data.decode("ascii")
        except (OSError, ValueError):
            raise ReplayTokenConfigurationError("Unable to read the replay credential file") from None

    if not token or len(token) > MAX_TOKEN_LENGTH or not re.fullmatch(_TOKEN_PATTERN, token):
        raise ReplayTokenConfigurationError("Invalid replay credential format")
    return token


def require_replay_token(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_replay_scheme)]
) -> None:
    """Authorize a replay mutation in the isolated S01 demo mode."""
    if os.getenv("OEE_MODE") != "demo":
        raise HTTPException(status_code=404, detail="Not found")

    unauthorized = HTTPException(
        status_code=401,
        detail="Replay authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    authorizations = request.headers.getlist("authorization")
    if credentials is None or len(authorizations) != 1 or len(authorizations[0]) > 1024:
        raise unauthorized
    match = _BEARER.fullmatch(authorizations[0])
    if match is None or len(match[1]) > MAX_TOKEN_LENGTH:
        raise unauthorized

    try:
        expected = read_replay_token()
    except ReplayTokenConfigurationError:
        raise HTTPException(status_code=503, detail="Replay authentication unavailable") from None

    # Compare fixed-length digests so the comparison cannot disclose token length.
    presented_digest = hashlib.sha256(match[1].encode("ascii")).digest()
    expected_digest = hashlib.sha256(expected.encode("ascii")).digest()
    if not hmac.compare_digest(presented_digest, expected_digest):
        raise unauthorized

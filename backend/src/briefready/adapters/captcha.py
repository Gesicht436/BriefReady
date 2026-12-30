from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger("briefready.captcha")

_MAX_CAPTCHA_RESPONSE_BYTES = 16_384  # 16 KB
_TEST_ALWAYS_PASS_SECRET = "1x0000000000000000000000000000000AA"  # noqa: S105
_TEST_ALWAYS_FAIL_SECRET = "2x0000000000000000000000000000000AA"  # noqa: S105


@dataclass(frozen=True, slots=True)
class CaptchaResult:
    ok: bool
    unavailable: bool = False
    error_message: str | None = None


class TurnstileVerifier:
    """Server-side single-use Cloudflare Turnstile verifier."""

    def __init__(self, secret_key: str, verify_url: str, *, env: str) -> None:
        self._secret_key = secret_key
        self._verify_url = verify_url
        self._env = env

    async def verify(self, token: str | None, remote_ip: str | None = None) -> CaptchaResult:
        if not token or not token.strip():
            return CaptchaResult(
                ok=False,
                error_message="Verification check missing. Refresh and try again.",
            )

        clean_token = token.strip()
        if len(clean_token) > 4096:
            return CaptchaResult(
                ok=False,
                error_message="Verification check invalid. Refresh and try again.",
            )

        # In development/test, support Cloudflare's official test secret without network dependency
        if self._env in {"development", "test"} and self._secret_key == _TEST_ALWAYS_PASS_SECRET:
            if clean_token in {"invalid", "reused", "fail"}:
                return CaptchaResult(
                    ok=False,
                    error_message="Verification check failed. Please retry.",
                )
            return CaptchaResult(ok=True)
        if self._env in {"development", "test"} and self._secret_key == _TEST_ALWAYS_FAIL_SECRET:
            return CaptchaResult(ok=False, error_message="Verification check failed. Please retry.")

        payload: dict[str, str] = {"secret": self._secret_key, "response": clean_token}
        if remote_ip:
            payload["remoteip"] = remote_ip

        try:
            async with (
                httpx.AsyncClient(timeout=5.0) as client,
                client.stream("POST", self._verify_url, data=payload) as resp,
            ):
                if resp.status_code != 200:
                    logger.warning("captcha_verify_http_error status=%s", resp.status_code)
                    return CaptchaResult(
                        ok=False,
                        unavailable=True,
                        error_message=(
                            "Verification service is temporarily unavailable. "
                            "Please retry in a moment."
                        ),
                    )
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > _MAX_CAPTCHA_RESPONSE_BYTES:
                        raise ValueError("captcha_response_too_large")
                    chunks.append(chunk)
                data = json.loads(b"".join(chunks).decode("utf-8"))
        except httpx.HTTPError, ValueError:
            logger.warning("captcha_verify_unavailable")
            return CaptchaResult(
                ok=False,
                unavailable=True,
                error_message=(
                    "Verification service is temporarily unavailable. Please retry in a moment."
                ),
            )

        if data.get("success") is True:
            return CaptchaResult(ok=True)
        return CaptchaResult(
            ok=False,
            error_message="Verification check failed or expired. Please retry.",
        )

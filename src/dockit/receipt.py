"""Every command's only stdout output: one capped JSON receipt."""

import json
import sys

MAX_BYTES = 4096


def _encode(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _shrink(payload: dict, max_bytes: int) -> dict:
    """Drop the cheapest fields until the receipt fits.

    Order matters: warnings and content are advisory, stats and error are not.
    """
    payload = dict(payload)
    for key in ("warnings", "content"):
        while key in payload and len(_encode(payload).encode()) > max_bytes:
            payload["truncated"] = True
            value = payload[key]
            if isinstance(value, list) and len(value) > 1:
                payload[key] = value[: len(value) // 2]
            elif isinstance(value, str) and len(value) > 80:
                payload[key] = value[: len(value) // 2]
            else:
                payload.pop(key)
    return payload


def emit(cmd: str, *, ok: bool = True, out=None, stats=None, warnings=None,
         next_=None, error=None, hint=None, content=None,
         max_bytes: int = MAX_BYTES) -> dict:
    payload: dict = {"ok": ok, "cmd": cmd}
    for key, value in (("out", out), ("stats", stats), ("warnings", warnings),
                       ("content", content), ("next", next_),
                       ("error", error), ("hint", hint)):
        if value:
            payload[key] = value
    if len(_encode(payload).encode()) > max_bytes:
        payload = _shrink(payload, max_bytes)
    sys.stdout.write(_encode(payload) + "\n")
    return payload


def emit_error(cmd: str, err, max_bytes: int = MAX_BYTES) -> dict:
    return emit(cmd, ok=False,
                error={"code": err.code, "message": err.message},
                hint=err.hint, max_bytes=max_bytes)

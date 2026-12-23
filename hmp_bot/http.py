"""Small async HTTP helpers built on the standard library.

The bot deliberately avoids aiohttp/requests so it can be dropped into a
minimal SnowLuma container.  Blocking urllib calls run in a worker thread.
"""

from __future__ import annotations

import asyncio
import gzip
import http.client
import json
import time
import urllib.error
import urllib.request
import zlib
from typing import Any

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


class HttpError(Exception):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} for {url}")
        self.status = status
        self.url = url
        self.body = body


def _decode_body(raw: bytes, encoding: str) -> bytes:
    encoding = (encoding or "").lower()
    if "gzip" in encoding:
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    if "deflate" in encoding:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return raw
    return raw


def _get_once(
    url: str,
    timeout: float,
    headers: dict[str, str] | None,
    user_agent: str,
) -> tuple[bytes, str]:
    request_headers = {
        "User-Agent": user_agent,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            try:
                raw = response.read()
            except http.client.IncompleteRead as exc:
                # Some static CDNs close the TLS session just before the final
                # packet.  Keep the partial body only if it is actually useful.
                raw = exc.partial
                if len(raw) < 512:
                    raise
            raw = _decode_body(raw, response.headers.get("Content-Encoding", ""))
            return raw, response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise HttpError(exc.code, url, body) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HttpError(0, url, str(exc)) from exc


def get_bytes(
    url: str,
    *,
    timeout: float = 9.0,
    headers: dict[str, str] | None = None,
    user_agent: str = DEFAULT_UA,
) -> tuple[bytes, str]:
    last_error: HttpError | None = None
    for attempt in range(3):
        try:
            return _get_once(url, timeout, headers, user_agent)
        except HttpError as exc:
            last_error = exc
            if exc.status not in (0, 429, 500, 502, 503, 504) or attempt == 2:
                raise
            time.sleep(0.35 * (attempt + 1))
    assert last_error is not None
    raise last_error


def get_text(url: str, **kwargs: Any) -> str:
    raw, content_type = get_bytes(url, **kwargs)
    charset = "utf-8"
    if "charset=" in content_type.lower():
        charset = content_type.lower().split("charset=", 1)[1].split(";", 1)[0].strip()
    return raw.decode(charset or "utf-8", "replace")


def get_json(url: str, **kwargs: Any) -> Any:
    headers = kwargs.pop("headers", None) or {}
    text = get_text(url, headers={"Accept": "application/json", **headers}, **kwargs)
    return json.loads(text)


def get_bytes_sync(url: str, **kwargs: Any) -> bytes:
    return get_bytes(url, **kwargs)[0]


async def aget_bytes(url: str, **kwargs: Any) -> tuple[bytes, str]:
    return await asyncio.to_thread(get_bytes, url, **kwargs)


async def aget_text(url: str, **kwargs: Any) -> str:
    return await asyncio.to_thread(get_text, url, **kwargs)


async def aget_json(url: str, **kwargs: Any) -> Any:
    return await asyncio.to_thread(get_json, url, **kwargs)


async def aget_bytes_sync(url: str, **kwargs: Any) -> bytes:
    return await asyncio.to_thread(get_bytes_sync, url, **kwargs)

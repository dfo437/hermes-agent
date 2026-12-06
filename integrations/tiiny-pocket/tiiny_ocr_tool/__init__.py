"""Hermes OCR tool plugin for a local Tiiny Pocket."""

from __future__ import annotations

import base64
import ipaddress
import json
import mimetypes
import os
import socket
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

DEFAULT_BASE_URL = "http://openai.api.tiiny/v1"
OCR_MODEL = "PaddlePaddle/PP-OCRv6-Medium"
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _normalize_local_base_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    if (parts.scheme not in {"http", "https"} or not parts.hostname
            or parts.username or parts.password or parts.query or parts.fragment):
        raise ValueError("Enter an http(s) base URL without embedded credentials or query parameters.")
    _ = parts.port
    host = parts.hostname.lower().rstrip(".")
    allowed = host in {"openai.api.tiiny", "localhost"} or host.endswith(".local")
    if not allowed:
        try:
            address = ipaddress.ip_address(host)
            allowed = address.is_private or address.is_loopback or address.is_link_local
        except ValueError:
            allowed = False
    if not allowed:
        raise ValueError("Use the documented Tiiny hostname, a .local host, or a private LAN IP only.")

    path = parts.path.rstrip("/")
    if not path:
        path = "/v1"
    elif not path.endswith("/v1"):
        raise ValueError("The OpenAI-compatible base URL must end in /v1.")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _require_local_dns(base_url: str) -> str:
    normalized = _normalize_local_base_url(base_url)
    parts = urlsplit(normalized)
    host = parts.hostname or ""
    try:
        resolved = {item[4][0] for item in socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))}
    except OSError as exc:
        raise ValueError("Could not resolve the Tiiny endpoint locally; refusing the request.") from exc
    if not resolved:
        raise ValueError("No local address found for the Tiiny endpoint.")
    for value in resolved:
        address = ipaddress.ip_address(value.split("%", 1)[0])
        if not (address.is_private or address.is_loopback or address.is_link_local):
            raise ValueError("The endpoint resolved to a non-local address; refusing the request.")
    return normalized


def build_ocr_request(base_url: str, api_key: str, image_path: str) -> Request:
    if not api_key.strip():
        raise ValueError("TIINY_API_KEY is not configured.")
    image_file = Path(image_path).expanduser()
    try:
        if not image_file.is_file():
            raise ValueError("The image path is not a regular file.")
        if image_file.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the 20 MiB safety limit.")
        image_bytes = image_file.read_bytes()
    except OSError as exc:
        raise ValueError("Could not read the supplied image file.") from exc

    mime_type, _ = mimetypes.guess_type(image_file.name)
    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError("Use an image file with a recognized extension, such as PNG or JPEG.")
    data_uri = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    encoded_model = quote(OCR_MODEL, safe="")
    body = json.dumps({"input": data_uri, "response_format": "json"}).encode("utf-8")
    return Request(
        f"{_normalize_local_base_url(base_url)}/ocr?model={encoded_model}",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )


def extract_ocr_text(payload: dict) -> str:
    try:
        text = payload["data"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Tiiny returned an unexpected OCR response shape.") from exc
    if not isinstance(text, str):
        raise ValueError("Tiiny OCR response text was not a string.")
    return text


def register(ctx) -> None:
    schema = {
        "name": "tiiny_ocr_image",
        "description": (
            "Extract text from one local image using the configured Tiiny Pocket. "
            "Call only for an image path supplied or explicitly approved by the user."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "description": "Path to the specific local image the user asked to OCR.",
                }
            },
            "required": ["image_path"],
        },
    }

    def handler(args, **kwargs) -> str:
        del kwargs
        settings = ctx.get_config() or {}
        base_url = str(settings.get("base_url") or DEFAULT_BASE_URL).strip()
        api_key = os.environ.get("TIINY_API_KEY", "").strip()
        try:
            local_base = _require_local_dns(base_url)
            request = build_ocr_request(local_base, api_key, str(args.get("image_path") or ""))
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            with opener.open(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
            result = {"ok": True, "model": OCR_MODEL, "text": extract_ocr_text(payload)}
        except HTTPError as exc:
            result = {"ok": False, "error": f"Tiiny OCR returned HTTP {exc.code}."}
        except (ValueError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            result = {"ok": False, "error": str(exc)}
        return json.dumps(result, ensure_ascii=False)

    ctx.register_tool(
        name="tiiny_ocr_image",
        toolset="tiiny",
        schema=schema,
        handler=handler,
        check_fn=lambda: bool(os.environ.get("TIINY_API_KEY")),
    )
    from .three_d import register_3d_tool
    register_3d_tool(ctx)

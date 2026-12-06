#!/usr/bin/env python3
"""Small, fail-closed starter for Tiiny's OpenAI-compatible inference API.

No CLI, network request, or device operation is run on import. The default is
print-only; pass --send to make a request. Keep the API key in TIINY_API_KEY,
not in this file or in chat. Tiiny documents `tiiny auth key` as the local CLI
command for retrieving its API key and endpoint URLs; run it yourself only if
needed, and do not share its output. [1]

This starter exposes GET /models, POST /chat/completions, and POST /ocr for the documented PP-OCRv6 model. It does not load/unload/download/delete models or invoke device-management operations.
"""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import mimetypes
import os
import socket
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

DEFAULT_BASE_URL = "http://openai.api.tiiny/v1"
DEFAULT_OCR_MODEL = "PaddlePaddle/PP-OCRv6-Medium"


class NoRedirect(HTTPRedirectHandler):
    """Never forward an Authorization header to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def require_local_target(base_url: str) -> str:
    """Return a normalized URL only if DNS resolves exclusively to local IPs."""
    parts = urlsplit(base_url)
    if parts.scheme != "http":
        raise ValueError("Expected the documented local HTTP endpoint (http://).")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Set TIINY_BASE_URL to a plain base URL without credentials or query.")

    host = parts.hostname
    try:
        resolved = {item[4][0] for item in socket.getaddrinfo(host, parts.port or 80)}
    except OSError as exc:
        raise ValueError(f"Cannot resolve {host}; refusing to send anything.") from exc
    if not resolved:
        raise ValueError(f"No addresses found for {host}; refusing to send anything.")

    for address in resolved:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not (ip.is_private or ip.is_loopback or ip.is_link_local):
            raise ValueError(f"{host} resolves to a non-local address; refusing to send anything.")

    return base_url.rstrip("/")


def build_request(base_url: str, api_key: str, action: str, model: str | None,
                  prompt: str | None, image_path: str | None = None) -> Request:
    if action == "models":
        url = f"{base_url}/models"
        return Request(url, headers={"Authorization": f"Bearer {api_key}"})

    if action == "chat":
        if not model:
            raise ValueError("Set TIINY_MODEL to a model ID first.")
        if not prompt:
            raise ValueError("Pass --prompt for the chat action.")
        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }).encode("utf-8")
        return Request(
            f"{base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

    if action == "ocr":
        if not image_path:
            raise ValueError("Pass --image with a local image file for OCR.")
        image_file = Path(image_path).expanduser()
        try:
            image_bytes = image_file.read_bytes()
        except OSError as exc:
            raise ValueError(f"Cannot read image file: {image_file}") from exc
        mime_type, _ = mimetypes.guess_type(image_file.name)
        if not mime_type or not mime_type.startswith("image/"):
            raise ValueError("The OCR input must have a recognized image file extension.")
        image_data = base64.b64encode(image_bytes).decode("ascii")
        data_uri = f"data:{mime_type};base64,{image_data}"
        model_id = model or DEFAULT_OCR_MODEL
        encoded_model = quote(model_id, safe="")
        body = json.dumps({
            "input": data_uri,
            "response_format": "json",
        }).encode("utf-8")
        return Request(
            f"{base_url}/ocr?model={encoded_model}",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

    raise ValueError("Unsupported action.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Call Tiiny inference, safely and explicitly.")
    parser.add_argument("action", choices=("models", "chat", "ocr"), help="List models, chat, or OCR an image")
    parser.add_argument("--prompt", help="Prompt for the chat action")
    parser.add_argument("--image", help="Local image path for the OCR action")
    parser.add_argument("--send", action="store_true", help="Actually send the local API request")
    args = parser.parse_args()
    if args.action == "ocr" and not args.image:
        parser.error("ocr requires --image PATH")

    base_url = os.environ.get("TIINY_BASE_URL", DEFAULT_BASE_URL)
    api_key = os.environ.get("TIINY_API_KEY", "")
    model = None if args.action == "ocr" else os.environ.get("TIINY_MODEL")

    if not args.send:
        # Do not resolve DNS or read/print credentials in print-only mode.
        if args.action == "models":
            path = "/models"
        elif args.action == "chat":
            path = "/chat/completions"
        else:
            path = f"/ocr?model={quote(DEFAULT_OCR_MODEL, safe='')}"
        print(f"Print-only: {args.action.upper()} {base_url.rstrip('/')}{path}")
        print("No image was read, and no DNS lookup, CLI command, or network request was made. Add --send to opt in.")
        return 0

    if not api_key:
        print("Set TIINY_API_KEY in your shell environment; do not put it in this file.", file=sys.stderr)
        return 2

    try:
        local_base = require_local_target(base_url)
        request = build_request(local_base, api_key, args.action, model, args.prompt, args.image)
        # Disable environment proxies and redirects to avoid sending the key elsewhere.
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (ValueError, URLError, HTTPError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        # Avoid printing request headers, key, or an untrusted server response body.
        print(f"Request stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.action == "models":
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif args.action == "ocr":
        try:
            text = payload["data"][0]["text"]
        except (KeyError, IndexError, TypeError):
            print("OCR response did not include data[0].text.", file=sys.stderr)
            return 1
        print(text)
    else:
        try:
            print(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            print("Response did not match the expected chat-completions shape.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Local Tiiny Pocket Hunyuan3D tool for Hermes.

The 3D route contract follows the Tiiny Studio device-API implementation. No
network activity occurs on import; requests are sent only when the tool runs.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import time
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

DEFAULT_3D_MODEL = "Tencent/Hunyuan3D-2.1"
DEFAULT_BASE_URL = "http://openai.api.tiiny/v1"
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_ARTIFACT_BYTES = 200 * 1024 * 1024
DEFAULT_TARGET_FACES = 40_000
DEFAULT_PRECISION = "draft"
DEFAULT_QUALITY = "balance"
POLL_INTERVAL_SECONDS = 2
STAGE_TIMEOUT_SECONDS = 900

DEFAULT_STAGE_INPUTS = {
    "shape": ("image",),
    "simplify": ("mesh",),
    "texture": ("image", "mesh"),
    "export": ("material_artifact", "mesh_glb"),
}
TERMINAL_FAILURES = {"failed", "cancelled", "error"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_local_base_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    if (parts.scheme not in {"http", "https"} or not parts.hostname
            or parts.username or parts.password or parts.query or parts.fragment):
        raise ValueError("Enter an http(s) Tiiny base URL without embedded credentials or query parameters.")
    try:
        _ = parts.port
    except ValueError as exc:
        raise ValueError("The Tiiny base URL has an invalid port.") from exc
    host = parts.hostname.lower().rstrip(".")
    allowed = host in {"openai.api.tiiny", "localhost"} or host.endswith(".local")
    if not allowed:
        try:
            address = ipaddress.ip_address(host)
            allowed = address.is_private or address.is_loopback or address.is_link_local
        except ValueError:
            allowed = False
    if not allowed:
        raise ValueError("Use openai.api.tiiny, a .local hostname, or a private LAN IP only.")
    path = parts.path.rstrip("/")
    if not path:
        path = "/v1"
    elif not path.endswith("/v1"):
        raise ValueError("The Tiiny API base URL must end in /v1.")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def require_local_dns(base_url: str) -> str:
    normalized = normalize_local_base_url(base_url)
    parts = urlsplit(normalized)
    host = parts.hostname or ""
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(
            host, parts.port or (443 if parts.scheme == "https" else 80)
        )}
    except OSError as exc:
        raise ValueError("Could not resolve the Tiiny endpoint locally; refusing the request.") from exc
    if not addresses:
        raise ValueError("No local address found for the Tiiny endpoint.")
    for value in addresses:
        address = ipaddress.ip_address(value.split("%", 1)[0])
        if not (address.is_private or address.is_loopback or address.is_link_local):
            raise ValueError("The Tiiny endpoint resolved to a non-local address; refusing the request.")
    return normalized


def _model_url(base_url: str, suffix: str, model: str) -> str:
    if not model.strip():
        raise ValueError("A 3D model ID is required.")
    return f"{normalize_local_base_url(base_url)}{suffix}?model={quote(model, safe='')}"


def build_3d_capabilities_request(base_url: str, api_key: str, model: str = DEFAULT_3D_MODEL) -> Request:
    if not api_key.strip():
        raise ValueError("TIINY_API_KEY is not configured.")
    return Request(
        _model_url(base_url, "/3d/capabilities", model),
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        method="GET",
    )


def build_3d_status_request(base_url: str, api_key: str, model: str, task_id: str) -> Request:
    if not api_key.strip():
        raise ValueError("TIINY_API_KEY is not configured.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(task_id)):
        raise ValueError("Tiiny returned an invalid 3D task ID.")
    return Request(
        _model_url(base_url, f"/3d/tasks/{quote(str(task_id), safe='')}", model),
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        method="GET",
    )


def build_3d_cancel_request(base_url: str, api_key: str, model: str, task_id: str) -> Request:
    status_request = build_3d_status_request(base_url, api_key, model, task_id)
    parts = urlsplit(status_request.full_url)
    cancel_url = urlunsplit((parts.scheme, parts.netloc, parts.path + "/cancel", parts.query, ""))
    return Request(
        cancel_url,
        data=b"",
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        method="POST",
    )


def _clean_filename(value: str) -> str:
    name = Path(value).name.replace('"', "_").replace("\r", "_").replace("\n", "_")
    return name or "input.bin"


def _multipart(fields: list[tuple[str, str]], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = "----HermesTiiny3D" + secrets.token_hex(16)
    chunks: list[bytes] = []
    for name, value in fields:
        chunks.extend((
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            value.encode("utf-8"),
            b"\r\n",
        ))
    for field, (filename, data, mime_type) in files.items():
        if not re.fullmatch(r"[A-Za-z0-9_]+", field):
            raise ValueError("Invalid multipart field name.")
        safe_name = _clean_filename(filename)
        chunks.extend((
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{field}"; filename="{safe_name}"\r\n'.encode(),
            f"Content-Type: {mime_type}\r\n\r\n".encode(),
            data,
            b"\r\n",
        ))
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def build_3d_stage_request(
    base_url: str,
    api_key: str,
    model: str,
    stage: str,
    params: dict,
    files: dict[str, tuple[str, bytes, str]],
) -> Request:
    if not api_key.strip():
        raise ValueError("TIINY_API_KEY is not configured.")
    if stage not in DEFAULT_STAGE_INPUTS:
        raise ValueError("Unsupported Hunyuan3D stage.")
    body, content_type = _multipart(
        [("stage", stage), ("params", json.dumps(params, separators=(",", ":")))], files
    )
    return Request(
        _model_url(base_url, "/3d/tasks", model),
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": content_type,
        },
        method="POST",
    )


def build_3d_pipeline_plan(
    *, texture: bool = True, target_faces: int = DEFAULT_TARGET_FACES,
    precision: str = DEFAULT_PRECISION, quality: str = DEFAULT_QUALITY, seed: int | None = None,
) -> list[tuple[str, dict]]:
    if target_faces not in {0, 10_000, 40_000, 100_000}:
        raise ValueError("target_faces must be 0, 10000, 40000, or 100000.")
    if precision not in {"draft", "standard", "high"}:
        raise ValueError("precision must be draft, standard, or high.")
    if quality not in {"fast", "balance", "quality"}:
        raise ValueError("quality must be fast, balance, or quality.")
    if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool) or seed < 0 or seed > 2**31 - 1):
        raise ValueError("seed must be a non-negative 32-bit integer.")
    common = {"output_precision": precision, "inference_quality": quality}
    if seed is not None:
        common["seed"] = seed
    plan = [("shape", common)]
    if target_faces:
        plan.append(("simplify", {"target_faces": target_faces}))
    if texture:
        plan.extend([("texture", common.copy()), ("export", {})])
    return plan


def _data(payload: dict) -> dict:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ValueError("Tiiny returned an unexpected 3D response shape.")
    return data


def _payload_bytes(value) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError("Tiiny returned a 3D artifact without inline data.")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("Tiiny returned invalid base64 for a 3D artifact.") from exc
    if not data or len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError("Tiiny returned an empty or oversized 3D artifact.")
    return data


def parse_3d_stage_outputs(payload: dict) -> dict[str, tuple[str, bytes, str]]:
    data = _data(payload)
    if data.get("status") != "completed":
        raise ValueError("The Tiiny 3D task is not complete.")
    output = data.get("result", {}).get("output") if isinstance(data.get("result"), dict) else None
    if not isinstance(output, dict):
        raise ValueError("Tiiny completed a 3D task without output artifacts.")
    items = output.get("artifacts")
    if not isinstance(items, list) or not items:
        payload_key = next((k for k in ("glb", "artifact", "image", "mesh", "material")
                            if isinstance(output.get(k), str) and output.get(k)), None)
        if payload_key is None:
            raise ValueError("Tiiny completed a 3D task without inline artifacts.")
        items = [{
            "artifact_type": output.get("artifact_type") or ("mesh_glb" if payload_key == "glb" else payload_key),
            "filename": output.get("filename"),
            "mime_type": output.get("mime_type"),
            "payload_key": payload_key,
        }]
    found: dict[str, tuple[str, bytes, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("artifact_type") or "")
        payload_key = item.get("payload_key")
        if not isinstance(payload_key, str) or payload_key not in output:
            payload_key = next((k for k in ("glb", "artifact", "image", "mesh", "material")
                                if isinstance(output.get(k), str) and output.get(k)), None)
        if not payload_key:
            raise ValueError("Tiiny returned a referenced 3D artifact; Hunyuan3D requires inline output.")
        filename = _clean_filename(str(item.get("filename") or ("model.glb" if kind == "mesh_glb" else f"{kind or 'artifact'}.bin")))
        mime = str(item.get("mime_type") or ("model/gltf-binary" if filename.lower().endswith(".glb") else "application/octet-stream"))
        artifact = (filename, _payload_bytes(output[payload_key]), mime)
        if kind == "mesh_glb" or filename.lower().endswith(".glb"):
            found["mesh"] = artifact
            found["mesh_glb"] = artifact
        elif kind.startswith("material") or kind == "material":
            found["material"] = artifact
            found["material_artifact"] = artifact
        elif kind == "image" or mime.startswith("image/"):
            found["image"] = artifact
        elif kind:
            found[kind] = artifact
            found[f"{kind}_artifact"] = artifact
    if not found:
        raise ValueError("Tiiny returned no usable 3D artifacts.")
    return found


def _stage_files(stage: str, caps: dict, artifacts: dict[str, tuple[str, bytes, str]]) -> dict[str, tuple[str, bytes, str]]:
    declared = caps.get("inputs", {}).get(stage) if isinstance(caps.get("inputs"), dict) else None
    input_names = tuple(x for x in declared if isinstance(x, str)) if isinstance(declared, list) and declared else DEFAULT_STAGE_INPUTS[stage]
    files: dict[str, tuple[str, bytes, str]] = {}
    for input_name in input_names:
        if input_name == "image":
            artifact = artifacts.get("image")
            field = "image"
        elif input_name == "mesh":
            artifact = artifacts.get("mesh") or artifacts.get("mesh_glb")
            field = "mesh"
        elif input_name == "mesh_glb":
            artifact = artifacts.get("mesh_glb") or artifacts.get("mesh")
            field = "mesh"
        elif input_name == "material_artifact":
            artifact = artifacts.get("material_artifact") or artifacts.get("material")
            field = "material"
        else:
            artifact = artifacts.get(input_name) or artifacts.get(f"{input_name}_artifact")
            field = input_name
        if artifact is None:
            raise ValueError(f"The {stage} stage is missing its required {input_name} input.")
        files[field] = artifact
    return files


def _open_json(request: Request, timeout: int, opener=None) -> dict:
    opener = opener or build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read()
    except HTTPError as exc:
        raise RuntimeError(f"Tiiny returned HTTP {exc.code} for the 3D request.") from None
    except URLError as exc:
        raise RuntimeError("Could not reach the local Tiiny 3D endpoint.") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Tiiny returned a non-JSON 3D response.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Tiiny returned an unexpected 3D response shape.")
    return payload


def run_3d_pipeline(
    *, base_url: str, api_key: str, image_bytes: bytes, image_filename: str, image_mime: str,
    model: str = DEFAULT_3D_MODEL, texture: bool = True, target_faces: int = DEFAULT_TARGET_FACES,
    precision: str = DEFAULT_PRECISION, quality: str = DEFAULT_QUALITY, seed: int | None = None,
    request_func: Callable | None = None, sleep_func: Callable = time.sleep,
    poll_interval: float = POLL_INTERVAL_SECONDS, stage_timeout: float = STAGE_TIMEOUT_SECONDS,
    clock_func: Callable = time.monotonic,
) -> tuple[bytes, list[str]]:
    if not api_key.strip():
        raise ValueError("TIINY_API_KEY is not configured.")
    normalized = normalize_local_base_url(base_url)
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("The source image is empty or exceeds the 20 MiB limit.")
    if not image_mime.startswith("image/"):
        raise ValueError("The source file must be a recognized image.")
    image = (_clean_filename(image_filename), image_bytes, image_mime)
    send = request_func or _open_json
    caps_payload = send(build_3d_capabilities_request(normalized, api_key, model), 30)
    caps = _data(caps_payload)
    supported = caps.get("stages")
    required = {stage for stage, _ in build_3d_pipeline_plan(
        texture=texture, target_faces=target_faces, precision=precision, quality=quality, seed=seed
    )}
    if not isinstance(supported, list) or not required.issubset(set(supported)):
        raise ValueError("The selected Tiiny model does not report all required Hunyuan3D stages.")
    precision_options = caps.get("output_precisions")
    if isinstance(precision_options, dict) and precision_options and precision not in precision_options:
        raise ValueError("The selected precision is not supported by the loaded Tiiny model.")
    quality_options = caps.get("inference_qualities")
    if isinstance(quality_options, list) and quality_options and quality not in quality_options:
        raise ValueError("The selected quality is not supported by the loaded Tiiny model.")
    plan = build_3d_pipeline_plan(
        texture=texture, target_faces=target_faces, precision=precision, quality=quality, seed=seed
    )
    artifacts: dict[str, tuple[str, bytes, str]] = {"image": image}
    completed: list[str] = []
    for stage, params in plan:
        files = _stage_files(stage, caps, artifacts)
        submission = send(build_3d_stage_request(normalized, api_key, model, stage, params, files), 120)
        task_id = _data(submission).get("task_id")
        if task_id is None or not str(task_id):
            raise ValueError(f"Tiiny did not return a task ID for the {stage} stage.")
        status_request = build_3d_status_request(normalized, api_key, model, str(task_id))
        deadline = clock_func() + stage_timeout
        while True:
            if poll_interval:
                sleep_func(poll_interval)
            if clock_func() >= deadline:
                try:
                    cancel = build_3d_cancel_request(normalized, api_key, model, str(task_id))
                    send(cancel, 15)
                except Exception:
                    pass
                raise TimeoutError(f"The Tiiny {stage} stage exceeded the {int(stage_timeout)} second limit and was cancelled.")
            status_payload = send(status_request, 30)
            status_data = _data(status_payload)
            status = str(status_data.get("status") or "").lower()
            if status == "completed":
                artifacts.update(parse_3d_stage_outputs(status_payload))
                completed.append(stage)
                break
            if status in TERMINAL_FAILURES:
                reason = status_data.get("error") or status_data.get("message") or status
                raise RuntimeError(f"Tiiny {stage} stage failed: {str(reason)[:300]}")
    final = artifacts.get("mesh_glb") or artifacts.get("mesh")
    if final is None or not final[0].lower().endswith(".glb"):
        raise ValueError("The Tiiny 3D pipeline finished without a GLB model.")
    return final[1], completed


def _read_source_image(image_path: str) -> tuple[bytes, str, str]:
    path = Path(image_path).expanduser()
    if not path.is_file():
        raise ValueError("The image path is not a regular file.")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("The source image exceeds the 20 MiB limit.")
    mime, _ = mimetypes.guess_type(path.name)
    if not mime or not mime.startswith("image/"):
        raise ValueError("Use an image file with a recognized extension, such as PNG or JPEG.")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError("Could not read the supplied image file.") from exc
    return raw, path.name, mime


def _save_glb(glb: bytes, output_path: str | None) -> Path:
    if output_path:
        path = Path(output_path).expanduser()
        if path.suffix.lower() != ".glb":
            raise ValueError("The output path must end in .glb.")
    else:
        downloads = Path.home() / "Downloads"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = downloads / f"tiiny-hunyuan3d-{stamp}-{os.getpid()}.glb"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as stream:
            stream.write(glb)
    except FileExistsError as exc:
        raise ValueError("The output file already exists; choose a new output_path.") from exc
    return path.resolve()


def register_3d_tool(ctx) -> None:
    schema = {
        "name": "tiiny_make_3d",
        "description": (
            "Create a textured GLB 3D model on the configured local Tiiny Pocket using "
            "Tencent/Hunyuan3D-2.1 by default. This launches a multi-stage render and can take several minutes. "
            "Only use the exact local image path the user supplied or explicitly approved; do not load, download, "
            "or unload Tiiny models."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string", "description": "Path to the specific local source image."},
                "output_path": {"type": "string", "description": "Optional new .glb path. Defaults to a unique file in ~/Downloads."},
                "texture": {"type": "boolean", "default": True, "description": "Run texturing and export the final GLB."},
                "target_faces": {"type": "integer", "enum": [0, 10000, 40000, 100000], "default": 40000},
                "precision": {"type": "string", "enum": ["draft", "standard", "high"], "default": "draft"},
                "quality": {"type": "string", "enum": ["fast", "balance", "quality"], "default": "balance"},
                "seed": {"type": "integer", "description": "Optional non-negative random seed."},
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
            local_base = require_local_dns(base_url)
            image_bytes, image_name, image_mime = _read_source_image(str(args.get("image_path") or ""))
            glb, stages = run_3d_pipeline(
                base_url=local_base,
                api_key=api_key,
                image_bytes=image_bytes,
                image_filename=image_name,
                image_mime=image_mime,
                texture=bool(args.get("texture", True)),
                target_faces=int(args.get("target_faces", DEFAULT_TARGET_FACES)),
                precision=str(args.get("precision", DEFAULT_PRECISION)),
                quality=str(args.get("quality", DEFAULT_QUALITY)),
                seed=args.get("seed"),
            )
            path = _save_glb(glb, str(args["output_path"]) if args.get("output_path") else None)
            result = {"ok": True, "model": DEFAULT_3D_MODEL, "glb_path": str(path), "bytes": len(glb), "stages": stages}
        except (ValueError, RuntimeError, TimeoutError, OSError, URLError) as exc:
            result = {"ok": False, "error": str(exc)[:500]}
        return json.dumps(result, ensure_ascii=False)

    ctx.register_tool(
        name="tiiny_make_3d",
        toolset="tiiny",
        schema=schema,
        handler=handler,
        check_fn=lambda: bool(os.environ.get("TIINY_API_KEY")),
    )

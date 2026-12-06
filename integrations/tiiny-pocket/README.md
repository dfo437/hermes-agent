# Tiiny Pocket tools for Hermes

This bundle has separate Hermes extensions: the `tiiny-provider/` model-provider profile for chat and `tiiny_ocr_tool/` general plugin (`tiiny-pocket-tools`) for `tiiny_ocr_image` and `tiiny_make_3d`. Hermes loads model-provider profiles and callable tools through separate extension interfaces.[4][5]

The active Hermes profile lists both `tiiny-pocket` and `tiiny-pocket-tools` as enabled. Hermes reported the new tool registrations as deferred until the next session. I did not inspect the API key or contact the Tiiny device. The source packages are `tiiny-provider/` and `tiiny_ocr_tool/`; the tools plugin has its own base-URL setting, which should point to the same local Tiiny as the provider.[4]

The Tiiny endpoint default is `http://openai.api.tiiny/v1`.[1] OCR and 3D route details are based on community-maintained sources; no Tiiny CLI or device API call was made. Local unit tests use request builders and in-memory responses only.

See [`tiiny-provider/README.md`](tiiny-provider/README.md) and [`tiiny_ocr_tool/README.md`](tiiny_ocr_tool/README.md) for setup details. The interactive diagram remains at [`tiiny_routes.html`](tiiny_routes.html).

## Standalone API example (optional)

- Importing the script does nothing.
- Default mode is print-only. It does not run `tiiny`, resolve DNS, or make a request.
- `--send` is required for network access. Before sending, the script only allows a hostname resolving entirely to private, loopback, or link-local IP addresses.
- Environment proxies and HTTP redirects are disabled so the bearer key is not forwarded elsewhere.
- Only `GET /models`, `POST /chat/completions`, and `POST /ocr` are implemented. Device-changing actions are intentionally absent.
- The docs show an `http://` endpoint, so use a trusted LAN; HTTP does not encrypt the API key in transit.

## Configure manually

Run `tiiny auth key` yourself only if needed. Its output contains a secret; do not paste it into chat or commit it. Set the returned values in your shell environment without adding them to this file:

```sh
export TIINY_BASE_URL='http://openai.api.tiiny/v1'
export TIINY_API_KEY='(set this privately in your shell)'
export TIINY_MODEL='(model ID reported by your Tiiny setup)'
```

Print-only previews (these do not call Tiiny):

```sh
uv run python tiiny_native_api.py models
uv run python tiiny_native_api.py chat --prompt 'Say hello'
```

Only when you decide to make a real request, and after confirming the host resolves to your Tiiny on the LAN:

```sh
uv run python tiiny_native_api.py models --send
uv run python tiiny_native_api.py chat --prompt 'Say hello' --send
```

## OCR with PP-OCRv6-Medium

The OCR action sends the local image as a base64 data URI to Tiiny's `POST /v1/ocr?model=PaddlePaddle%2FPP-OCRv6-Medium` route with `response_format: json`; it prints the text field from the first `data` entry in the response.[6][7] OCR uses the built-in PP-OCRv6-Medium model ID, independently of `TIINY_MODEL` (which is only for chat).

Print-only preview, no image read or network request:

```sh
uv run python tiiny_native_api.py ocr --image /path/to/scan.png
```

To send the image to the Tiiny on the local network, explicitly add `--send`:

```sh
uv run python tiiny_native_api.py ocr --image /path/to/scan.png --send
```

No Tiiny CLI command or Tiiny API request was run. The offline unit test checked request construction only; it did not contact the device. These CLI examples are not live-tested.

## 3D with Hunyuan3D-2.1

The Hermes tool plugin registers `tiiny_make_3d` with default model ID `Tencent/Hunyuan3D-2.1` (canonical Tiiny catalog casing). It runs shape, simplify, texture and export stages, then saves a GLB under `~/Downloads` by default. The model must already be installed and loaded. Its route contract follows the community-maintained Tiiny Studio device API notes; only offline request/pipeline tests were run, not a live Tiiny call. See [`tiiny_ocr_tool/README.md`](tiiny_ocr_tool/README.md) for safeguards and limitations.

## Sources

[1] https://dev.tiiny.ai — Tiiny Developers: Overview
[4] https://hermes-agent.nousresearch.com/docs/developer-guide/plugins — Hermes Agent: Plugins
[5] https://hermes-agent.nousresearch.com/docs/developer-guide/model-provider-plugin — Hermes Agent: Model Provider Plugins
[6] https://github.com/thezolon/tiiny-api-notes/blob/main/docs/RECIPES.md — Tiiny API Notes: Recipes
[7] https://github.com/thezolon/tiiny-api-notes/blob/main/docs/API.md — Tiiny API Notes: API reference

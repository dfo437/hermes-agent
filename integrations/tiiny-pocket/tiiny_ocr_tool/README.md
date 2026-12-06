# Tiiny Pocket tools for Hermes

This is a general Hermes tool plugin, separate from the `tiiny-pocket` model-provider profile. It registers `tiiny_ocr_image` and `tiiny_make_3d`; both use the same `TIINY_API_KEY` and plugin base-URL setting.

## Install

Install this directory as `$HERMES_HOME/plugins/tiiny-pocket-tools/` and enable/reload the plugin in Hermes. Configure its Tiiny API base URL and key in the plugin settings. Keep this URL aligned with the model-provider URL if you use both; the settings are separate.

## 3D tool

`tiiny_make_3d` creates a textured GLB using the canonical Tiiny model ID `Tencent/Hunyuan3D-2.1` by default. It runs the model's `shape → simplify → texture → export` stages, defaults to draft precision, balanced sampling and a 40k polygon target, and saves a unique `.glb` under `~/Downloads` unless `output_path` is supplied. The full run can take several minutes.

The model must already be installed and loaded on the Tiiny. This tool does not load, unload, download, or delete models. Call it only for the exact local image path supplied or approved by the user; it does not scan directories. It restricts endpoints to Tiiny/local-network hosts, verifies DNS resolves only to local IPs, disables proxies and redirects, and never logs the API key or image bytes.

The route contract follows the community-maintained Tiiny Studio implementation and its `docs/DEVICE-API.md`: `/v1/3d/capabilities`, multipart `POST /v1/3d/tasks?model=...`, task polling, and inline Hunyuan3D artifacts. That source reports Hunyuan3D-2.1 tested on TiinyOS 0.1.37, but this plugin has not been tested against your firmware. Its offline tests use in-memory responses only. The default endpoint uses HTTP, which does not encrypt the bearer key in transit; keep it on a trusted LAN.

## OCR tool

`tiiny_ocr_image` sends a local image to `POST /v1/ocr?model=PaddlePaddle%2FPP-OCRv6-Medium` as a base64 data URI and returns the extracted text. The OCR route details come from unofficial community-maintained Tiiny API notes, not the official SDK overview, and are firmware-dependent.

## Sources

- Hermes plugin guide: https://hermes-agent.nousresearch.com/docs/developer-guide/plugins
- Tiiny Studio device API notes: https://github.com/thezolon/tiiny-studio/blob/main/docs/DEVICE-API.md
- Tiiny Studio 3D workflow: https://github.com/thezolon/tiiny-studio/blob/main/rust/studio-core/src/media/mesh.rs
- Community OCR recipe: https://github.com/thezolon/tiiny-api-notes/blob/main/docs/RECIPES.md
- Community OCR API reference: https://github.com/thezolon/tiiny-api-notes/blob/main/docs/API.md

# Tiiny Pocket model provider for Hermes

This is a Hermes `model-provider` plugin. It registers a `ProviderProfile` named `tiiny-pocket` using the documented OpenAI-compatible Tiiny inference base URL. Hermes routes model requests through its `chat_completions` transport; no Tiiny-specific API adapter is needed while the endpoint remains OpenAI-compatible.[1][2][5]

## Install location

Copy this directory to:

```text
$HERMES_HOME/plugins/model-providers/tiiny-pocket/
```

Hermes discovers user model-provider plugins from that directory. The profile is then selectable as provider `tiiny-pocket` (alias `tiiny`).[5]

## Configure with the Tiiny provider flow

Selecting `Tiiny Pocket` in Hermes' `hermes model` wizard prompts for the API base URL, a masked API key, and a model ID. The key is saved through Hermes' secure environment helper; the model and base URL are persisted through Hermes' public model-setup helper. The flow does not run `tiiny auth key` or probe `/models`. The documented default is `http://openai.api.tiiny/v1`.[1][5]

The endpoint field accepts the documented Tiiny hostname, `.local` hosts, or private/loopback/link-local IPs. It does not perform DNS lookups, so verify that `openai.api.tiiny` resolves to your Tiiny on the LAN before using it. The base URL is saved in the model config, not `.env`.

Hermes' generic Custom Endpoint wizard also prompts for a URL, key, and model, but it saves the provider as `custom`. Use the Tiiny-specific flow above to retain provider ID `tiiny-pocket`.[2][5]

## Scope and limitations

This provider is for LLM inference, not device-management tools. It does not declare vision or tool-calling capabilities because the available overview does not establish those for a particular Tiiny model. Hermes discovers models from the compatible provider endpoint; model-specific capabilities should be declared only after verification.[1][5]

OCR and 3D operations stay outside the model-provider profile. The separate `../tiiny_ocr_tool/` general plugin registers `tiiny_ocr_image` and `tiiny_make_3d`; it shares `TIINY_API_KEY` but has its own base-URL setting. The 3D tool defaults to `Tencent/Hunyuan3D-2.1` and follows the community-maintained Tiiny Studio route implementation; it was not live-tested against a device. The standalone `../tiiny_native_api.py` script remains an optional direct client. OCR route details come from unofficial community-maintained Tiiny API notes; no Tiiny API call was made to verify your firmware.[4][6][7]

## Sources

[1] https://dev.tiiny.ai — Tiiny Developers: Overview
[2] https://hermes-agent.nousresearch.com/docs/integrations/providers — Hermes Agent: Providers
[4] https://hermes-agent.nousresearch.com/docs/developer-guide/plugins — Hermes Agent: Plugins
[5] https://hermes-agent.nousresearch.com/docs/developer-guide/model-provider-plugin — Hermes Agent: Model Provider Plugins
[6] https://github.com/thezolon/tiiny-api-notes/blob/main/docs/RECIPES.md — Tiiny API Notes: Recipes
[7] https://github.com/thezolon/tiiny-api-notes/blob/main/docs/API.md — Tiiny API Notes: API reference

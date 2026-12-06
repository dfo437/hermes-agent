"""Hermes model-provider profile for Tiiny Pocket's OpenAI-compatible API."""

from providers import register_provider
from providers.base import ProviderProfile


def _tiiny_model_setup_flow(config, current_model, args):
    """Prompt for a local Tiiny endpoint and save model selection securely.

    This runs only when the user selects Tiiny from Hermes' model setup flow.
    It does not launch Tiiny CLI commands or probe the endpoint.
    """
    from ipaddress import ip_address
    from urllib.parse import urlsplit, urlunsplit

    from hermes_cli.cli_output import line_input
    from hermes_cli.config import get_env_value, save_env_value_secure
    from hermes_cli.model_setup import persist_model_selection
    from hermes_cli.secret_prompt import masked_secret_prompt

    model_config = config.get("model") if isinstance(config, dict) else {}
    model_config = model_config if isinstance(model_config, dict) else {}
    default_url = (
        str(model_config.get("base_url") or "").strip()
        or "http://openai.api.tiiny/v1"
    )
    existing_key = get_env_value("TIINY_API_KEY") or ""
    existing_provider = str(model_config.get("provider") or "").strip()
    default_model = ""
    if existing_provider in {"tiiny-pocket", "tiiny"}:
        default_model = str(current_model or model_config.get("default") or "").strip()

    print("Tiiny Pocket setup (local endpoints only):")
    try:
        entered_url = line_input(f"API base URL [{default_url}]: ").strip()
        entered_key = masked_secret_prompt("Tiiny API key [blank keeps saved key]: ").strip()
        model_id = line_input(f"Model ID [{default_model or 'required'}]: ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        print("Setup cancelled.")
        return

    raw_url = entered_url or default_url
    model_id = model_id or default_model
    if not model_id:
        print("No model ID entered. Setup cancelled.")
        return

    try:
        parts = urlsplit(raw_url)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username or parts.password or parts.query or parts.fragment):
            raise ValueError("Enter an http(s) API base URL without embedded credentials or query parameters.")
        _ = parts.port  # Reject malformed or out-of-range ports.
        host = parts.hostname.lower().rstrip(".")
        is_local = host == "openai.api.tiiny" or host == "localhost" or host.endswith(".local")
        if not is_local:
            try:
                address = ip_address(host)
                is_local = address.is_private or address.is_loopback or address.is_link_local
            except ValueError:
                is_local = False
        if not is_local:
            raise ValueError("Use the documented Tiiny hostname, a .local host, or a private LAN IP only.")
        path = parts.path.rstrip("/")
        if not path:
            path = "/v1"
        elif not path.endswith("/v1"):
            raise ValueError("The OpenAI-compatible base URL must end in /v1.")
        base_url = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    except ValueError as exc:
        print(f"Invalid Tiiny endpoint: {exc}")
        return

    api_key = entered_key or existing_key
    if not api_key:
        print("No API key provided. Setup cancelled.")
        return

    if entered_key:
        saved_secret = save_env_value_secure("TIINY_API_KEY", entered_key)
        if not isinstance(saved_secret, dict) or not saved_secret.get("success"):
            print("Could not save the API key securely. Setup cancelled.")
            return

    saved_model = persist_model_selection(
        model_id,
        "tiiny-pocket",
        base_url=base_url,
        api_mode="chat_completions",
    )
    if isinstance(config, dict) and isinstance(saved_model, dict):
        config["model"] = dict(saved_model)
    print(f"Tiiny provider configured for {model_id} at {base_url}.")


register_provider(
    ProviderProfile(
        name="tiiny-pocket",
        aliases=("tiiny",),
        display_name="Tiiny Pocket",
        description="Tiiny Pocket · OpenAI-compatible inference",
        env_vars=("TIINY_API_KEY",),
        base_url="http://openai.api.tiiny/v1",
        api_mode="chat_completions",
        auth_type="api_key",
        model_setup_flow=_tiiny_model_setup_flow,
    )
)

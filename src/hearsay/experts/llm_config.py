"""
Single source of LLM configuration.

Every script and knowledge source gets its LLM client from here instead of hardcoding a
base_url / model / token budget. Change the provider or model in ONE place (or via env vars)
and the whole project follows. This fixes the previous scatter where each script hardcoded
its own, inconsistent values.

Configuration precedence (highest first):
  1. explicit arguments to make_client(...)
  2. environment variables (see below)
  3. the DEFAULTS below

Environment variables (single model):
  HEARSAY_LLM_BASE_URL   default https://api.deepseek.com/v1
  HEARSAY_LLM_MODEL      default deepseek-flash
  HEARSAY_LLM_API_KEY    the API key; falls back to DEEPSEEK_API_KEY for convenience
  HEARSAY_LLM_MAX_TOKENS default unset (server default); set an int to cap output
  HEARSAY_LLM_TIMEOUT    default 600 (seconds; reasoning models can be slow)

For a local model (LM Studio), set e.g.:
  HEARSAY_LLM_BASE_URL=http://localhost:1234/v1  HEARSAY_LLM_MODEL=<local-model>  (no key)

Multiple models (several distinct agents on one board):
  HEARSAY_LLM_MODELS   a list of agent specs, one per LLM, each on its own OpenAI-compatible
                       endpoint. Agents are separated by ';'; fields within an agent by ','
                       as key=value. Fields: name, model, base_url, api_key_env (the NAME of
                       the env var holding that provider's key), thinking (on/off), max_tokens.
                       The key comes ONLY from that entry's api_key_env — no implicit global
                       fallback, so one provider's key is never sent to another endpoint. An
                       entry with no api_key_env runs keyless (e.g. a local model). Other
                       omitted fields fall back to the single-model env/DEFAULTS above.
                       When HEARSAY_LLM_MODELS is unset, the single-model path is used (one
                       agent), so existing setups are unchanged.

  Example (one DeepSeek agent + one local agent):
    HEARSAY_LLM_MODELS="name=deepseek, model=deepseek-flash,
      base_url=https://api.deepseek.com/v1, api_key_env=DEEPSEEK_API_KEY;
      name=local, model=llama-3.1-8b, base_url=http://localhost:1234/v1"
"""
import os

from hearsay.experts.llm_client import OpenAICompatClient

DEFAULTS = {
    "base_url": "https://api.deepseek.com/v1",
    "model": "deepseek-flash",
    "timeout": 600.0,
    "max_tokens": None,
}


def _env(name, fallback=None):
    val = os.environ.get(name)
    return val if val not in (None, "") else fallback


def get_api_key() -> str | None:
    """API key from HEARSAY_LLM_API_KEY, falling back to DEEPSEEK_API_KEY."""
    return _env("HEARSAY_LLM_API_KEY") or _env("DEEPSEEK_API_KEY")


def require_api_key() -> str:
    """Return the API key or exit with a clear message. For scripts that need a remote LLM."""
    key = get_api_key()
    if not key:
        raise SystemExit(
            "No LLM API key set. Set one of:\n"
            '  $env:HEARSAY_LLM_API_KEY = "sk-..."   (preferred)\n'
            '  $env:DEEPSEEK_API_KEY   = "sk-..."    (fallback)'
        )
    return key


def _env_bool(name):
    """Return True/False/None from an env var ('1','true','on' -> True; '0','false','off' ->
    False; unset -> None)."""
    v = _env(name)
    if v is None:
        return None
    return v.strip().lower() in ("1", "true", "on", "yes", "enabled")


def make_client(
    *,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    thinking: bool | None = None,
) -> OpenAICompatClient:
    """Build a configured client. Explicit args win, then env vars, then DEFAULTS.

    thinking: whether the model's internal reasoning pass is enabled. Default (here) is
    DISABLED, which forces a reasoning model to externalize intermediate hypotheses into the
    visible output instead of hiding them in its reasoning trace. Override with the
    HEARSAY_LLM_THINKING env var, or pass thinking=True explicitly."""
    env_max = _env("HEARSAY_LLM_MAX_TOKENS")
    env_thinking = _env_bool("HEARSAY_LLM_THINKING")
    if thinking is None:
        thinking = env_thinking if env_thinking is not None else False
    return OpenAICompatClient(
        base_url=base_url or _env("HEARSAY_LLM_BASE_URL", DEFAULTS["base_url"]),
        model=model or _env("HEARSAY_LLM_MODEL", DEFAULTS["model"]),
        api_key=api_key if api_key is not None else get_api_key(),
        timeout=timeout if timeout is not None
                else float(_env("HEARSAY_LLM_TIMEOUT", DEFAULTS["timeout"])),
        max_tokens=max_tokens if max_tokens is not None
                   else (int(env_max) if env_max else DEFAULTS["max_tokens"]),
        thinking=thinking,
    )


# --- Multiple models -----------------------------------------------------------------------

def _parse_models_spec(spec: str) -> list[dict]:
    """Parse HEARSAY_LLM_MODELS into a list of field dicts. Agents split on ';', fields on
    ',', each field 'key=value'. Whitespace and empty entries are ignored. Raises ValueError
    on a malformed entry (a field without '=', or an agent with no 'model')."""
    agents = []
    for i, chunk in enumerate(spec.split(";")):
        chunk = chunk.strip()
        if not chunk:
            continue
        fields = {}
        for part in chunk.split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                raise ValueError(f"model spec field #{i} missing '=': {part!r}")
            k, v = part.split("=", 1)
            fields[k.strip()] = v.strip()
        if not fields.get("model"):
            raise ValueError(f"model spec #{i} has no 'model' field: {chunk!r}")
        agents.append(fields)
    return agents


def _client_from_fields(fields: dict) -> OpenAICompatClient:
    """Build one client from a parsed spec dict. Missing non-key fields fall back to the
    single-model env/DEFAULTS. The key comes ONLY from this entry's 'api_key_env' — there is
    no implicit global fallback in multi-model mode, so one provider's key is never silently
    sent to another endpoint. An entry with no 'api_key_env' gets no key (e.g. a local model).
    Accepts 'api_key_env=HEARSAY_LLM_API_KEY' (or DEEPSEEK_API_KEY) to opt into the shared key."""
    key_env = fields.get("api_key_env")
    api_key = _env(key_env) if key_env else None
    thinking = None
    if "thinking" in fields:
        thinking = fields["thinking"].strip().lower() in ("1", "true", "on", "yes", "enabled")
    max_tokens = int(fields["max_tokens"]) if fields.get("max_tokens") else None
    timeout = float(fields["timeout"]) if fields.get("timeout") \
        else float(_env("HEARSAY_LLM_TIMEOUT", DEFAULTS["timeout"]))
    # Build directly (not via make_client) so the key is strictly this entry's — make_client
    # would re-apply the global get_api_key() fallback on a None key.
    return OpenAICompatClient(
        base_url=fields.get("base_url") or _env("HEARSAY_LLM_BASE_URL", DEFAULTS["base_url"]),
        model=fields["model"],
        api_key=api_key,
        timeout=timeout,
        max_tokens=max_tokens,
        thinking=thinking,
    )


def model_specs() -> list[dict]:
    """The configured model specs from HEARSAY_LLM_MODELS, or [] if unset.
    Each dict has at least 'model'; 'name' defaults to the model id when omitted."""
    raw = _env("HEARSAY_LLM_MODELS")
    if not raw:
        return []
    specs = _parse_models_spec(raw)
    for n, s in enumerate(specs):
        s.setdefault("name", s["model"])
    return specs


def make_agents(**ks_kwargs):
    """Build one LLMHypothesisKS per configured model.

    - If HEARSAY_LLM_MODELS is set, returns one agent per entry, each with its own client,
      a distinct name, and a distinct id_prefix (so their claim ids never collide).
    - If unset, returns a single agent from the single-model make_client() — identical to the
      previous behaviour.

    ks_kwargs (e.g. question, max_hypotheses) are passed to every agent. Imported lazily to
    avoid a config<->ks import cycle."""
    from hearsay.experts.llm_hypothesis import LLMHypothesisKS

    specs = model_specs()
    if not specs:
        return [LLMHypothesisKS(llm=make_client(), name="agent", id_prefix="a", **ks_kwargs)]

    agents = []
    used_prefixes = set()
    for spec in specs:
        name = spec["name"]
        # Derive a short, unique id_prefix from the name (fall back to a01, a02, ... on clash).
        prefix = "".join(ch for ch in name.lower() if ch.isalnum())[:6] or "a"
        base_prefix = prefix
        n = 1
        while prefix in used_prefixes:
            n += 1
            prefix = f"{base_prefix}{n}"
        used_prefixes.add(prefix)
        agents.append(LLMHypothesisKS(
            llm=_client_from_fields(spec), name=name, id_prefix=prefix, **ks_kwargs))
    return agents

"""
Tests for LLM configuration: single-model default and the multi-model (several-agents) path.

No network: these exercise parsing and client/agent construction only. The clients built are
OpenAICompatClient instances whose fields we inspect; nothing calls .complete().
"""
import pytest

from hearsay.experts import llm_config
from hearsay.experts.llm_client import OpenAICompatClient
from hearsay.experts.llm_hypothesis import LLMHypothesisKS


@pytest.fixture(autouse=True)
def _clear_llm_env(monkeypatch):
    """Start every test from a clean env so one test's vars don't leak into another."""
    for var in ("HEARSAY_LLM_MODELS", "HEARSAY_LLM_BASE_URL", "HEARSAY_LLM_MODEL",
                "HEARSAY_LLM_API_KEY", "DEEPSEEK_API_KEY", "HEARSAY_LLM_MAX_TOKENS",
                "HEARSAY_LLM_THINKING", "HEARSAY_LLM_TIMEOUT"):
        monkeypatch.delenv(var, raising=False)


# ---- single-model default (unchanged behaviour) --------------------------------------------

def test_no_models_var_yields_one_agent():
    agents = llm_config.make_agents(max_hypotheses=3)
    assert len(agents) == 1
    assert isinstance(agents[0], LLMHypothesisKS)
    assert agents[0].name == "agent"
    assert agents[0].id_prefix == "a"
    assert agents[0].max_hypotheses == 3
    # falls back to the DeepSeek default endpoint/model
    assert agents[0].llm.base_url == "https://api.deepseek.com/v1"
    assert agents[0].llm.model == "deepseek-flash"


def test_model_specs_empty_when_unset():
    assert llm_config.model_specs() == []


# ---- parsing -------------------------------------------------------------------------------

def test_parse_two_agents_fields():
    spec = ("name=deepseek, model=deepseek-flash, base_url=https://api.deepseek.com/v1, "
            "api_key_env=DEEPSEEK_API_KEY; name=local, model=llama-3.1-8b, "
            "base_url=http://localhost:1234/v1")
    parsed = llm_config._parse_models_spec(spec)
    assert len(parsed) == 2
    assert parsed[0]["name"] == "deepseek"
    assert parsed[0]["model"] == "deepseek-flash"
    assert parsed[0]["base_url"] == "https://api.deepseek.com/v1"
    assert parsed[0]["api_key_env"] == "DEEPSEEK_API_KEY"
    assert parsed[1]["model"] == "llama-3.1-8b"
    assert parsed[1]["base_url"] == "http://localhost:1234/v1"


def test_parse_ignores_blank_entries_and_trims():
    parsed = llm_config._parse_models_spec("  ;; name=x, model=m ;  ")
    assert len(parsed) == 1
    assert parsed[0]["model"] == "m"


def test_parse_rejects_field_without_equals():
    with pytest.raises(ValueError):
        llm_config._parse_models_spec("name=x, model")


def test_parse_rejects_entry_without_model():
    with pytest.raises(ValueError):
        llm_config._parse_models_spec("name=x, base_url=http://h/v1")


# ---- multi-agent construction --------------------------------------------------------------

def test_make_agents_builds_one_per_model(monkeypatch):
    monkeypatch.setenv(
        "HEARSAY_LLM_MODELS",
        "name=deepseek, model=deepseek-flash, base_url=https://api.deepseek.com/v1, "
        "api_key_env=DEEPSEEK_API_KEY; "
        "name=local, model=llama-3.1-8b, base_url=http://localhost:1234/v1",
    )
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek")

    agents = llm_config.make_agents(max_hypotheses=4)
    assert len(agents) == 2

    a, b = agents
    assert a.name == "deepseek" and b.name == "local"
    # distinct id prefixes so claim ids never collide
    assert a.id_prefix != b.id_prefix
    assert all(isinstance(x.llm, OpenAICompatClient) for x in agents)

    # each agent on its own endpoint/model
    assert a.llm.base_url == "https://api.deepseek.com/v1" and a.llm.model == "deepseek-flash"
    assert b.llm.base_url == "http://localhost:1234/v1" and b.llm.model == "llama-3.1-8b"

    # the deepseek agent used its named key; the local one has none (no api_key_env, no fallback)
    assert a.llm.api_key == "sk-deepseek"
    assert b.llm.api_key is None

    # ks_kwargs propagate to every agent
    assert all(x.max_hypotheses == 4 for x in agents)


def test_per_agent_key_env_is_independent(monkeypatch):
    monkeypatch.setenv(
        "HEARSAY_LLM_MODELS",
        "name=one, model=m1, base_url=http://h1/v1, api_key_env=KEY_ONE; "
        "name=two, model=m2, base_url=http://h2/v1, api_key_env=KEY_TWO",
    )
    monkeypatch.setenv("KEY_ONE", "sk-one")
    monkeypatch.setenv("KEY_TWO", "sk-two")
    a, b = llm_config.make_agents()
    assert a.llm.api_key == "sk-one"
    assert b.llm.api_key == "sk-two"


def test_duplicate_names_get_distinct_prefixes(monkeypatch):
    monkeypatch.setenv(
        "HEARSAY_LLM_MODELS",
        "name=gpt, model=m1, base_url=http://h1/v1; name=gpt, model=m2, base_url=http://h2/v1",
    )
    a, b = llm_config.make_agents()
    assert a.name == "gpt" and b.name == "gpt"
    assert a.id_prefix != b.id_prefix   # collision resolved


def test_name_defaults_to_model_when_omitted(monkeypatch):
    monkeypatch.setenv("HEARSAY_LLM_MODELS", "model=solo-model, base_url=http://h/v1")
    agents = llm_config.make_agents()
    assert len(agents) == 1
    assert agents[0].name == "solo-model"


def test_thinking_and_max_tokens_parsed(monkeypatch):
    monkeypatch.setenv(
        "HEARSAY_LLM_MODELS",
        "name=r, model=reasoner, base_url=http://h/v1, thinking=on, max_tokens=2048",
    )
    agent = llm_config.make_agents()[0]
    assert agent.llm.thinking is True
    assert agent.llm.max_tokens == 2048

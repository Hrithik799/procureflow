"""Provider-agnostic LLM layer with automatic failover.

Groq and OpenRouter use the OpenAI-compatible client. Gemini uses Google's native
LangChain integration, because Gemini's OpenAI-compatible endpoint requires "thought
signatures" to be echoed back on tool calls and the OpenAI client drops them (HTTP 400).
If a provider errors (rate limit, outage, bad key), the next one in the order is tried.
"""
import logging
import os

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

load_dotenv()
log = logging.getLogger("procureflow.llm")

PROVIDERS = {
    "gemini": {
        "kind": "google",
        "base_url": None,
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-2.5-flash",
    },
    "groq": {
        "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "openai/gpt-oss-120b",
    },
    "openrouter": {
        "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
        "default_model": "openrouter/free",
    },
}


def configured_providers() -> list[str]:
    """Providers that have an API key, in the configured order."""
    order = os.getenv("LLM_PROVIDER_ORDER", "gemini,groq,openrouter").split(",")
    return [p.strip() for p in order if p.strip() in PROVIDERS and os.getenv(PROVIDERS[p.strip()]["key_env"])]


def model_name(name: str) -> str:
    cfg = PROVIDERS[name]
    return os.getenv(cfg["model_env"], cfg["default_model"])


def build_client(name: str, tools: list | None = None):
    cfg = PROVIDERS[name]
    if cfg["kind"] == "google":
        client = ChatGoogleGenerativeAI(
            model=model_name(name),
            google_api_key=os.getenv(cfg["key_env"]),
            temperature=0,
            max_retries=0,  # fail fast so we can fail over instead of waiting
            timeout=30,
        )
    else:
        client = ChatOpenAI(
            model=model_name(name),
            api_key=os.getenv(cfg["key_env"]),
            base_url=cfg["base_url"],
            temperature=0,
            max_retries=0,
            timeout=30,
        )
    return client.bind_tools(tools) if tools else client


class FailoverLLM:
    """Tries each provider in order and returns the first successful response."""

    def __init__(self, tools: list | None = None, clients: list[tuple[str, object]] | None = None):
        if clients is None:
            names = configured_providers()
            if not names:
                raise RuntimeError("No LLM provider configured. Add a key to .env (see .env.example).")
            clients = [(n, build_client(n, tools)) for n in names]
        self.clients = clients
        self.last_provider: str | None = None
        self.providers_used: list[str] = []  # one entry per model call, in order

    def invoke(self, messages):
        errors = []
        for name, client in self.clients:
            try:
                response = client.invoke(messages)
                self.last_provider = name
                self.providers_used.append(name)
                return response
            except Exception as exc:  # noqa: BLE001 - any provider failure triggers failover
                log.warning("Provider %s failed: %s", name, exc)
                errors.append(f"{name}: {type(exc).__name__}")
        raise RuntimeError("All LLM providers failed -> " + "; ".join(errors))

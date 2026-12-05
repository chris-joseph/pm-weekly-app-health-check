"""Multi-provider OpenAI-compatible LLM client (OpenRouter, Groq, Gemini, DeepSeek, OpenAI)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

PROVIDER_CONFIGS: dict[str, dict[str, str]] = {
    "openrouter": {
        "env_key": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
    },
    "groq": {
        "env_key": "GROQ_API_KEY",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
    },
    "gemini": {
        "env_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.0-flash",
    },
    "deepseek": {
        "env_key": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    "openai": {
        "env_key": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
}


@dataclass
class LLMConfig:
    provider: str
    api_key: str
    base_url: str
    model: str


def resolve_llm_config(
    provider_override: str | None = None,
    api_key_override: str | None = None,
    model_override: str | None = None,
) -> LLMConfig | None:
    """Resolve an active LLM configuration from overrides or environment variables."""
    requested = (provider_override or os.getenv("LLM_PROVIDER", "auto")).strip().lower()
    if requested == "none":
        return None

    custom_base = os.getenv("LLM_BASE_URL", "").strip()

    if api_key_override and requested in PROVIDER_CONFIGS:
        cfg = PROVIDER_CONFIGS[requested]
        return LLMConfig(
            provider=requested,
            api_key=api_key_override.strip(),
            base_url=custom_base or cfg["base_url"],
            model=(model_override or os.getenv("LLM_MODEL") or cfg["default_model"]).strip(),
        )

    order = (
        [requested]
        if requested in PROVIDER_CONFIGS
        else ["openrouter", "groq", "gemini", "openai", "deepseek"]
    )
    for name in order:
        cfg = PROVIDER_CONFIGS[name]
        key = (api_key_override or os.getenv(cfg["env_key"], "")).strip()
        if key and not key.startswith("your_"):
            return LLMConfig(
                provider=name,
                api_key=key,
                base_url=custom_base or cfg["base_url"],
                model=(model_override or os.getenv("LLM_MODEL") or cfg["default_model"]).strip(),
            )
    return None


def get_configured_providers() -> dict[str, bool]:
    """Return boolean presence per configured LLM provider (never exposes key values)."""
    status: dict[str, bool] = {}
    for name, cfg in PROVIDER_CONFIGS.items():
        val = os.getenv(cfg["env_key"], "").strip()
        status[name] = bool(val and not val.startswith("your_"))
    return status


def chat_json(
    system_prompt: str,
    user_prompt: str,
    config: LLMConfig,
    temperature: float = 0.2,
    timeout: int = 45,
) -> dict[str, Any]:
    """Call an OpenAI-compatible chat completion endpoint and parse JSON output."""
    url = f"{config.base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    if config.provider == "openrouter":
        headers["HTTP-Referer"] = os.getenv("APP_PUBLIC_URL", "https://elssragbot.zanfort.com")
        headers["X-Title"] = "Groww Feedback Pulse Workflow"

    payload: dict[str, Any] = {
        "model": config.model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = content.strip("`")
        if content.startswith("json"):
            content = content[4:].strip()
    return json.loads(content)

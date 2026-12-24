"""Which brain thinks on a call. The deployment's LLM_PROVIDER is the ceiling, the agent picks within it:

    LLM_PROVIDER=rules (default)   → RuleBrain on every call (free, offline), whatever the agent asks
    LLM_PROVIDER=openrouter        → OpenRouterBrain for agents whose brain is "openrouter" (PAID); refused at
                                     startup without LLM_API_KEY; agents set to "rules" keep the rule brain

One CostMeter per process: LLM_MAX_COST_USD caps the spending of this running copy of the app.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import Settings
from app.schemas.agent_spec import AgentSpec
from app.voice.brains.base import Brain
from app.voice.brains.llm_client import CostMeter, LLMClient
from app.voice.brains.openrouter import OpenRouterBrain
from app.voice.brains.rules import RuleBrain
from app.voice.speech.factory import ProviderNotConfigured


def check_llm(settings: Settings) -> None:
    if settings.llm_provider == "openrouter" and not settings.llm_api_key:
        raise ProviderNotConfigured("LLM_PROVIDER=openrouter needs LLM_API_KEY")


@lru_cache
def _meter(limit_usd: float) -> CostMeter:
    return CostMeter(limit_usd=limit_usd)


def brain_name(settings: Settings, spec: AgentSpec) -> str:
    return "openrouter" if settings.llm_provider == "openrouter" and spec.brain.provider == "openrouter" else "rules"


def build_brain(settings: Settings, spec: AgentSpec) -> Brain:
    check_llm(settings)
    if brain_name(settings, spec) == "rules":
        return RuleBrain()
    assert settings.llm_api_key is not None
    client = LLMClient(settings.llm_base_url, settings.llm_api_key.get_secret_value(), spec.brain.model,
                       _meter(settings.llm_max_cost_usd))
    return OpenRouterBrain(client)

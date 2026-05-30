"""OpenAI-compatible LLM client.

Works with OpenAI, Azure OpenAI, Ollama, LM Studio, vLLM, or any
OpenAI-compatible API. Configured via environment variables.
"""

from __future__ import annotations

from functools import lru_cache

import structlog
from langchain_openai import ChatOpenAI

from career_tracker.config import get_settings

logger = structlog.get_logger(__name__)


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    """Return a cached ChatOpenAI instance configured from settings.

    The client supports structured output via ``.with_structured_output()``
    and can be used directly in LangGraph nodes.
    """
    settings = get_settings()

    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        api_key=settings.openai_api_key or "not-set",
        base_url=settings.openai_api_base,
        max_retries=2,
        request_timeout=60,
    )

    logger.info(
        "llm.initialized",
        model=settings.llm_model,
        base_url=settings.openai_api_base,
        temperature=settings.llm_temperature,
    )
    return llm


def get_structured_llm(schema: type) -> ChatOpenAI:
    """Return an LLM bound to produce structured output matching a Pydantic schema.

    Args:
        schema: A Pydantic model class. The LLM will be constrained to
                produce JSON matching this schema.

    Usage::

        from career_tracker.models import EmailClassification
        llm = get_structured_llm(EmailClassification)
        result = llm.invoke("Classify this email...")
        # result is an EmailClassification instance
    """
    return get_llm().with_structured_output(schema)

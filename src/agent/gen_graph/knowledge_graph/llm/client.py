"""Unified LLM call layer using Cloudflare's OpenAI-compatible API."""

import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable, Optional, Type, TypeVar
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError
from knowledge_graph.db.events import log_event

# بارگذاری متغیرهای محیطی
load_dotenv()

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_AUTH_TOKEN = os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN", "")
LLM_MODEL = os.getenv("LLM_MODEL", "@cf/openai/gpt-oss-20b")
# Keep a finite output cap so a long response cannot consume the full context.
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "8192"))
DEFAULT_PROMPT_VERSION = "v1"

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# امضای تابع جنریتور برای تست‌پذیری و ماک کردن
GenerateFn = Callable[[list[dict], Optional[str]], tuple[str, dict]]

# One OpenAI client per (base_url, api_key), shared by every call in the process.
# Building a client per call used to open a fresh TCP/TLS session for each of the
# ~1000+ requests a graph run makes; a shared client reuses the connection pool.
_CLIENT_CACHE: dict[tuple[str, str], Any] = {}
_CLIENT_LOCK = threading.Lock()


def _shared_client(base_url: str, api_key: str):
    """Return a cached OpenAI client so HTTP connections are reused across calls."""
    cache_key = (base_url, api_key)
    client = _CLIENT_CACHE.get(cache_key)
    if client is None:
        with _CLIENT_LOCK:
            client = _CLIENT_CACHE.get(cache_key)
            if client is None:
                from openai import OpenAI

                client = OpenAI(base_url=base_url, api_key=api_key)
                _CLIENT_CACHE[cache_key] = client
    return client


def _cloudflare_generate(messages: list[dict], system: Optional[str]) -> tuple[str, dict]:
    """Send a chat completion through the provider selected by SOURCE."""
    from openai import (
        APIConnectionError,
        APITimeoutError,
        InternalServerError,
        RateLimitError,
    )

    source = (os.getenv("SOURCE") or "cloudflare").strip().lower()
    if source == "gapgpt":
        api_key = os.getenv("AGENT_API_KEY") or os.getenv("AGENT_API_TOKEN") or ""
        base_url = (os.getenv("AGENT_BASE_URL") or "https://api.gapgpt.app/v1").strip()
        model = os.getenv("AGENT_MODEL") or ""
        if not api_key or not model:
            raise RuntimeError("Set AGENT_API_KEY and AGENT_MODEL in .env to use GapGPT.")
    elif source == "cloudflare":
        api_key = os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or CLOUDFLARE_AUTH_TOKEN
        if not api_key:
            raise RuntimeError("Set CLOUDFLARE_AUTH_TOKEN in .env to use Cloudflare.")
        account_id = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or os.getenv("AGENT_CLOUDFLARE_ACCOUNT_ID") or CLOUDFLARE_ACCOUNT_ID).strip()
        if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
            raise RuntimeError("Set CLOUDFLARE_ACCOUNT_ID to your Cloudflare account ID.")
        base_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
        model = os.getenv("LLM_MODEL", LLM_MODEL) or "@cf/openai/gpt-oss-20b"
    else:
        raise RuntimeError("SOURCE must be either 'gapgpt' or 'cloudflare'.")

    client = _shared_client(base_url, api_key)

    formatted_messages = []
    if system:
        formatted_messages.append({"role": "system", "content": system})
    formatted_messages.extend(messages)

    max_attempts = max(1, int(os.getenv("LLM_API_MAX_ATTEMPTS", "6")))
    base_delay = max(0.5, float(os.getenv("LLM_API_RETRY_BASE_SECONDS", "2")))
    # The retry loop below owns retries (with logging and backoff); passing
    # max_retries=0 stops the SDK from silently multiplying our attempts with
    # its own defaults (2 retries under a 600s timeout per attempt).
    request_timeout = max(5.0, float(os.getenv("LLM_API_TIMEOUT_SECONDS", "120")))
    response = None
    for attempt in range(max_attempts):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=formatted_messages,
                temperature=0.0,
                max_tokens=LLM_MAX_TOKENS,
                timeout=request_timeout,
                max_retries=0,
            )
            break
        except (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError) as exc:
            if isinstance(exc, RateLimitError):
                body = getattr(getattr(exc, "response", None), "text", "") or ""
                logger.warning("LLM API rate limit response: %s", body[:300])
                compact_body = body.lower().replace(" ", "")
                if "daily free allocation" in body.lower() or '"code":4006' in compact_body:
                    raise RuntimeError(
                        "Cloudflare Workers AI daily free neuron allocation is exhausted. "
                        "Wait for the allocation to reset or enable a paid Workers AI plan; "
                        "retrying this quota error cannot succeed."
                    ) from exc
            if attempt == max_attempts - 1:
                raise
            headers = getattr(getattr(exc, "response", None), "headers", None)
            retry_after = headers.get("retry-after") if headers is not None else None
            try:
                delay = float(retry_after) if retry_after is not None else base_delay * (2 ** attempt)
            except (TypeError, ValueError):
                delay = base_delay * (2 ** attempt)
            delay = min(max(delay, base_delay), 60.0)
            logger.warning(
                "LLM API %s (attempt %d/%d); retrying in %.1fs",
                type(exc).__name__, attempt + 1, max_attempts, delay,
            )
            time.sleep(delay)
    if response is None:
        raise RuntimeError("LLM API call failed after retries.")

    choice = response.choices[0]
    text = choice.message.content or ""

    usage = {
        "input_tokens": getattr(response.usage, "prompt_tokens", 0) if response.usage else 0,
        "output_tokens": getattr(response.usage, "completion_tokens", 0) if response.usage else 0,
        "finish_reason": choice.finish_reason,
    }
    return text, usage


def _extract_json(raw: str) -> str:
    """استخراج امن شیء JSON بیرونی و حذف تگ‌های مارک‌داون."""
    raw = raw.strip()
    raw = re.sub(r"^(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*$", "", raw)
    raw = raw.strip()

    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object found in output")
    return raw[start : end + 1]


class LLMOutputLimitError(RuntimeError):
    """The model's response was truncated before it could be validated."""


def call_llm(
    messages: list[dict],
    response_model: Type[T],
    system: Optional[str] = None,
    learner_id: Optional[Any] = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    generate: Optional[GenerateFn] = None,
    max_retries: int = 1,
) -> T:
    """
    فراخوانی مدل، اعتبارسنجی خروجی بر اساس Pydantic و لاگ کردن رخدادها در events.
    """
    gen = generate or _cloudflare_generate
    language = os.getenv("GRAPH_OUTPUT_LANGUAGE", "auto").strip().lower()
    if language not in {"auto", "fa", "en"}:
        raise ValueError("GRAPH_OUTPUT_LANGUAGE must be auto, fa, or en")
    if language != "auto":
        name = "Persian (فارسی)" if language == "fa" else "English"
        system = (system or "") + f"\nWrite human-readable output in {name}; preserve JSON keys, IDs, and exact referenced titles."
    source = (os.getenv("SOURCE") or "cloudflare").strip().lower()
    model_name = (os.getenv("AGENT_MODEL") if source == "gapgpt" else os.getenv("LLM_MODEL", LLM_MODEL)) or "unknown"
    history_messages = list(messages)
    last_error: Optional[Exception] = None

    for attempt in range(max_retries + 1):
        try:
            raw_text, usage = gen(history_messages, system)
        except Exception as api_err:
            logger.error("LLM API Call failed: %s", api_err)
            try:
                log_event(
                    type="llm_error",
                    payload={
                        "error_type": "api_error",
                        "error_message": str(api_err),
                        "attempt": attempt,
                    },
                    learner_id=learner_id,
                    model_version=model_name,
                    prompt_version=prompt_version,
                )
            except Exception:
                pass
            raise api_err

        try:
            clean_json = _extract_json(raw_text)
            parsed_data = response_model.model_validate_json(clean_json)

            # ثبت موفقیت در دیتابیس با پارامتر type مطابق events.py
            try:
                log_event(
                    type="llm_call",
                    payload={
                        "status": "success",
                        "attempt": attempt,
                        "usage": usage,
                        "output": parsed_data.model_dump(),
                    },
                    learner_id=learner_id,
                    model_version=model_name,
                    prompt_version=prompt_version,
                )
            except Exception as db_err:
                logger.warning("Could not log success event to DB: %s", db_err)

            return parsed_data

        except (ValueError, ValidationError) as err:
            last_error = err
            logger.warning("Attempt %d validation failed: %s (finish_reason=%s, output_tokens=%s)",
                           attempt, err, usage.get("finish_reason", "unknown"), usage.get("output_tokens", "unknown"))

            try:
                log_event(
                    type="llm_validation_error",
                    payload={
                        "status": "validation_failed",
                        "attempt": attempt,
                        "error": str(err),
                        "raw_output": raw_text,
                        "usage": usage,
                    },
                    learner_id=learner_id,
                    model_version=model_name,
                    prompt_version=prompt_version,
                )
            except Exception as db_err:
                logger.warning("Could not log validation error event to DB: %s", db_err)

            if attempt < max_retries:
                history_messages.append({"role": "assistant", "content": raw_text})
                history_messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous response caused a validation error: {err}. "
                            f"Please provide ONLY valid JSON matching the required schema."
                        ),
                    }
                )

    detail = " The model reached its output limit; try a smaller input or another model." if usage.get("finish_reason") == "length" else ""
    error_type = LLMOutputLimitError if usage.get("finish_reason") == "length" else RuntimeError
    raise error_type(f"call_llm failed after {max_retries + 1} attempts. Last error: {last_error}.{detail}")

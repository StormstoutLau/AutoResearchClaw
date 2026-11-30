"""Model limits registry (P-240 / P-239 W-1..W-3).

The deployment endpoint advertises its own limits on ``GET /v1/models``::

    {"id": "halogen-qwen3.8-flash-next",
     "context_length": 1048576,
     "max_tokens_cap": 65536,
     "max_tokens_default": 8192}

Hard-coding those numbers makes the pipeline wrong the moment the endpoint
changes, so the registry resolves them once per (base_url, model), caches the
result (including failures), and lets ``llm.limits`` in the config override any
field.

Defaults are deliberately conservative: an unknown endpoint keeps the
pre-P-240 behaviour (default 8,192 / cap 32,768 / no context budget).  The
65,536 tier and the token-based input budget therefore only activate when the
endpoint actually advertises them.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT_TOKENS = 8_192
DEFAULT_MAX_OUTPUT_TOKENS = 32_768
HARD_MAX_OUTPUT_TOKENS = 65_536

# Prompt sizing (W-3).  Code corpora measured on the B-station endpoint average
# ~2.7 characters per token (P-239 E1); 3.0 is a small safety margin.
CHARS_PER_TOKEN = 3.0
INPUT_BUDGET_RATIO = 0.25
INPUT_BUDGET_MAX_TOKENS = 250_000
LEGACY_PROMPT_CHARS = 140_000


@dataclass(frozen=True)
class ModelLimits:
    """Resolved capabilities of one (endpoint, model) pair."""

    context_length: int
    max_output_tokens: int
    default_output_tokens: int
    source: str = "default"  # endpoint | cache | override | fallback | default

    @property
    def known_context(self) -> bool:
        return self.context_length > 0


UNKNOWN_LIMITS = ModelLimits(
    context_length=0,
    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
    default_output_tokens=DEFAULT_OUTPUT_TOKENS,
    source="default",
)

_CACHE: dict[tuple[str, str], ModelLimits] = {}
_LOCK = threading.Lock()


def clear_cache() -> None:
    """Drop cached resolutions (tests, or after switching endpoints)."""
    with _LOCK:
        _CACHE.clear()


def parse_models_payload(payload: Any, model: str) -> ModelLimits | None:
    """Extract limits for *model* from a ``/v1/models`` payload.

    Returns ``None`` when the payload is not a model list or does not carry the
    requested id.  Both OpenAI-style ``context_length`` and vLLM-style
    ``max_model_len`` are accepted.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        return None
    for entry in data:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("id") or "") != model:
            continue
        context = _positive_int(entry.get("context_length")) or _positive_int(
            entry.get("max_model_len")
        )
        if not context:
            return None
        cap = (
            _positive_int(entry.get("max_tokens_cap"))
            or _positive_int(entry.get("max_output_tokens"))
            or context
        )
        default = (
            _positive_int(entry.get("max_tokens_default"))
            or DEFAULT_OUTPUT_TOKENS
        )
        return ModelLimits(
            context_length=context,
            max_output_tokens=min(cap, context),
            default_output_tokens=min(default, cap, context),
            source="endpoint",
        )
    return None


def resolve_limits(
    model: str,
    base_url: str,
    *,
    api_key: str = "",
    timeout: float = 5.0,
    override: dict[str, int] | None = None,
    use_cache: bool = True,
) -> ModelLimits:
    """Resolve limits for *model*, falling back to safe defaults.

    Never raises: an unreachable or non-conforming endpoint yields
    :data:`UNKNOWN_LIMITS` (cached, so a dead endpoint costs one probe per
    process).
    """
    model = str(model or "").strip()
    base_url = str(base_url or "").strip().rstrip("/")
    key = (base_url, model)
    if use_cache:
        with _LOCK:
            cached = _CACHE.get(key)
        if cached is not None:
            return _apply_override(cached, override)

    resolved: ModelLimits | None = None
    if base_url and model:
        try:
            payload = _fetch_models(base_url, api_key=api_key, timeout=timeout)
            resolved = parse_models_payload(payload, model)
        except Exception as exc:  # noqa: BLE001 - capability probe is best-effort
            logger.debug("model limits probe failed for %s: %s", key, exc)
    limits = resolved
    if limits is None:
        limits = ModelLimits(
            context_length=0,
            max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
            default_output_tokens=DEFAULT_OUTPUT_TOKENS,
            source="fallback",
        )
    if use_cache:
        with _LOCK:
            _CACHE[key] = limits
    return _apply_override(limits, override)


def output_ladder(
    limits: ModelLimits | None, *, start: int = DEFAULT_OUTPUT_TOKENS
) -> list[int]:
    """Escalation steps for output truncation, capped by the endpoint.

    ``start`` is always the first step; the fixed rungs 32,768 / 65,536 are
    appended only when they are larger than the previous step and do not exceed
    ``limits.max_output_tokens``.  An unknown endpoint therefore keeps the
    pre-P-240 ladder ``[start, 32768]``.
    """
    limit = limits or UNKNOWN_LIMITS
    cap = max(int(start), int(limit.max_output_tokens or 0))
    steps = [int(start)]
    for rung in (32_768, HARD_MAX_OUTPUT_TOKENS):
        if rung > steps[-1] and rung <= cap:
            steps.append(rung)
    return steps


def input_budget_tokens(
    limits: ModelLimits | None,
    *,
    ratio: float = INPUT_BUDGET_RATIO,
    max_tokens: int = INPUT_BUDGET_MAX_TOKENS,
) -> int:
    """Token budget for one prompt; 0 when the context length is unknown."""
    limit = limits or UNKNOWN_LIMITS
    if not limit.known_context:
        return 0
    ratio = min(max(float(ratio), 0.05), 0.9)
    return max(1_024, min(int(limit.context_length * ratio), int(max_tokens)))


def prompt_budget_chars(
    limits: ModelLimits | None,
    *,
    fallback_chars: int = LEGACY_PROMPT_CHARS,
) -> int:
    """Character equivalent of :func:`input_budget_tokens`.

    Unknown limits keep the legacy 140k-character cap, so providers without a
    models endpoint behave exactly as before.
    """
    tokens = input_budget_tokens(limits)
    if not tokens:
        return int(fallback_chars)
    return int(tokens * CHARS_PER_TOKEN)


def _apply_override(
    limits: ModelLimits, override: dict[str, int] | None
) -> ModelLimits:
    if not override:
        return limits
    context = _positive_int(override.get("context_length")) or limits.context_length
    cap = _positive_int(override.get("max_output_tokens")) or limits.max_output_tokens
    default = (
        _positive_int(override.get("default_output_tokens"))
        or limits.default_output_tokens
    )
    if context:
        cap = min(cap, context) if cap else context
        default = min(default, cap or context)
    return ModelLimits(
        context_length=context,
        max_output_tokens=cap,
        default_output_tokens=default,
        source="override",
    )


def _fetch_models(
    base_url: str, *, api_key: str, timeout: float
) -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(f"{base_url}/models", headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _positive_int(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0

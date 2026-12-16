"""Observed MCP footprint and separately sourced model usage of an eval run.

The sizes of definitions are compact serializations of the *recorded* definitions, not
wire bytes or provider-billed input. Reply bytes are original frame lengths from the trace.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

from mcph.tokens import estimate_tokens
from mcph.trace.analysis import Analysis


class _Measurement(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DefinitionSize(_Measurement):
    name: str
    serialized_bytes: int | None = None
    estimated_tokens: int | None = None


class ToolListSize(_Measurement):
    seq: int
    complete: bool
    redacted: bool = False
    definitions: list[DefinitionSize]
    serialized_bytes: int | None = None
    estimated_tokens: int | None = None


class ToolReplySize(_Measurement):
    seq: int
    name: str
    outcome: str
    frame_bytes: int | None = None
    text_tokens: int | None = None
    redacted: bool = False
    non_text: bool = False


class MCPFootprint(_Measurement):
    """Per-observation sizes and every client tool reply; peak indexes a complete, unredacted observation."""

    lists: list[ToolListSize]
    peak: int | None = None
    replies: list[ToolReplySize]
    list_requests: int
    """Includes unanswered requests with no observed reply."""


class ModelUsage(_Measurement):
    """Reported model counters, independent of the MCP footprint or configured budget cap."""

    source: Literal["cli", "api", "replay", "unknown"]
    model: str | None = None
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cost_source: Literal["cli_reported", "local_estimate"] | None = None
    budget_cap_usd: float | None = None


def _non_text(result: object) -> bool:
    if not isinstance(result, dict):
        return False
    if result.get("structuredContent") is not None:
        return True
    content = result.get("content")
    return isinstance(content, list) and any(not isinstance(part, dict) or part.get("type") != "text" for part in content)


def measure_mcp(analysis: Analysis) -> MCPFootprint:
    """Measure only the client-facing frames recorded in a trace (never upstream gateway frames)."""
    lists = []
    for observation in analysis.tool_observations:
        definitions = []
        for tool in observation.definitions:
            text = json.dumps(tool, separators=(",", ":"), ensure_ascii=False)
            definitions.append(DefinitionSize(
                name=tool["name"],
                serialized_bytes=None if observation.redacted else len(text.encode("utf-8")),
                estimated_tokens=None if observation.redacted else estimate_tokens(text),
            ))
        lists.append(ToolListSize(
            seq=observation.seq, complete=observation.complete, redacted=observation.redacted,
            definitions=definitions,
            serialized_bytes=sum(item.serialized_bytes or 0 for item in definitions) if not observation.redacted else None,
            estimated_tokens=sum(item.estimated_tokens or 0 for item in definitions) if not observation.redacted else None,
        ))
    eligible = [i for i, item in enumerate(lists) if item.complete and item.serialized_bytes is not None]
    peak = max(eligible, key=lambda i: lists[i].serialized_bytes or 0) if eligible else None
    replies = []
    for call in analysis.calls:
        non_text = _non_text(call.result) if call.outcome != "protocol_error" else False
        text_tokens = None if call.response_bytes is None or call.response_redacted or non_text else estimate_tokens(call.text)
        replies.append(ToolReplySize(
            seq=call.seq, name=call.name, outcome=call.outcome,
            frame_bytes=call.response_bytes, text_tokens=text_tokens,
            redacted=call.response_redacted, non_text=non_text,
        ))
    return MCPFootprint(
        lists=lists, peak=peak, replies=replies,
        list_requests=analysis.client_requests.get("tools/list", 0),
    )


def agent_usage(details: dict[str, object], *, budget_cap_usd: float | None = None) -> ModelUsage:
    """Extract only counters actually reported by a runner, never infer a price from its model."""
    agent = details.get("agent") or details.get("preset")
    source = "replay" if agent == "replay" else "cli" if agent in ("claude", "codex") else "unknown"
    usage = details.get("usage") if agent == "claude" else details.get("tokens")
    usage = usage if isinstance(usage, dict) else {}

    def count(key: str) -> int | None:
        value = usage.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

    cost = details.get("cost_usd")
    reported_cost = float(cost) if source == "cli" and isinstance(cost, (float, int)) and not isinstance(cost, bool) else None
    return ModelUsage(
        source=source,
        model=details.get("model") if isinstance(details.get("model"), str) else None,
        input_tokens=count("input_tokens"),
        cached_input_tokens=count("cache_read_input_tokens") if agent == "claude" else count("cached_input_tokens"),
        output_tokens=count("output_tokens"),
        cost_usd=reported_cost,
        cost_source="cli_reported" if reported_cost is not None else None,
        budget_cap_usd=budget_cap_usd,
    )

"""Project MCP reports into fixed-field telemetry before they leave the runner."""

from __future__ import annotations

import hmac
import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, StringConstraints

from mcph.config import RuleSetting
from mcph.doctor_report import Connection, DoctorJsonReport
from mcph.eval.checks import Verdict, rubric_name
from mcph.eval.json_report import OutcomeEntry, RunReport, TraceEntry
from mcph.mcp_client import ToolInfo
from mcph.rules import Outcome, Severity

if TYPE_CHECKING:
    from mcph.eval.estimate import CellPlan

KEY_ENV = "MCPH_REDACTION_KEY"
OpaqueID = Annotated[str, StringConstraints(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]
TargetKind = Literal["configured", "direct", "gateway"]


class TelemetryError(ValueError):
    """A redacted export could not be produced; do not print private inputs."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Export(_Model):
    schema_version: Literal[1]
    fingerprint_version: Literal[1]
    key_id: OpaqueID


class SchemaStats(_Model):
    fingerprint: OpaqueID
    properties: NonNegativeInt
    required: NonNegativeInt
    max_depth: NonNegativeInt


class Annotations(_Model):
    read_only_hint: bool | None
    destructive_hint: bool | None
    idempotent_hint: bool | None
    open_world_hint: bool | None


class ToolTelemetry(_Model):
    tool_id: OpaqueID
    target_id: OpaqueID
    estimated_tokens: NonNegativeInt
    description_fingerprint: OpaqueID | None
    input_schema: SchemaStats
    output_schema: SchemaStats | None
    annotations: Annotations


class InspectTelemetry(_Export):
    kind: Literal["inspect_telemetry"]
    token_estimator_version: Literal[1]
    target_id: OpaqueID
    transport: Literal["stdio", "http", "gateway"]
    tools_count: NonNegativeInt
    tools_tokens: NonNegativeInt
    tools: list[ToolTelemetry]


class RuleDefinition(_Model):
    rule_id: OpaqueID
    setting: RuleSetting


class RuleTelemetry(_Model):
    rule_id: OpaqueID
    outcome: Outcome
    warnings: NonNegativeInt
    errors: NonNegativeInt


class ServerTelemetry(_Model):
    target_id: OpaqueID
    transport: Literal["stdio", "http"]
    connection: Connection
    rules: list[RuleTelemetry]


class DoctorTelemetry(_Export):
    kind: Literal["doctor_telemetry"]
    scope: Literal["all", "selected"]
    run_warnings: NonNegativeInt
    rules: list[RuleDefinition]
    servers: list[ServerTelemetry]


Share = Annotated[float, Field(ge=0, le=1)]
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class ScoreTelemetry(_Model):
    rubric_id: OpaqueID
    setup_fingerprint: OpaqueID | None
    """Who judged and what was asked. Scores are comparable only when this is the same."""
    scored: NonNegativeInt
    mean: Share | None


class FailedCheck(_Model):
    check_id: OpaqueID
    runs: NonNegativeInt


class OutcomeTelemetry(_Model):
    """One task in one cell. A total is null unless every run behind it reported a value."""

    suite_id: OpaqueID
    task_id: OpaqueID
    cell_id: OpaqueID
    runs: NonNegativeInt
    runs_passed: NonNegativeInt
    required_pass_rate: Share
    passed: bool
    scores: list[ScoreTelemetry]
    failed_checks: list[FailedCheck]
    agent_cost_usd: Amount | None
    judge_cost_usd: Amount | None
    """New spend: a judgment that was reused costs nothing."""
    input_tokens: NonNegativeInt | None
    output_tokens: NonNegativeInt | None


class EvalTelemetry(_Export):
    kind: Literal["eval_telemetry"]
    outcomes: list[OutcomeTelemetry]


class CellEstimate(_Model):
    suite_id: OpaqueID
    cell_id: OpaqueID
    runs: NonNegativeInt
    tasks: NonNegativeInt
    judgments: NonNegativeInt
    """An upper bound."""
    tools_count: NonNegativeInt | None
    tools_tokens: NonNegativeInt | None
    """Null for a replay, which has no live server."""


class EvalEstimateTelemetry(_Export):
    kind: Literal["eval_estimate_telemetry"]
    token_estimator_version: Literal[1]
    cells: list[CellEstimate]


def eval_telemetry_json_schema() -> dict[str, Any]:
    return EvalTelemetry.model_json_schema()


def eval_estimate_telemetry_json_schema() -> dict[str, Any]:
    return EvalEstimateTelemetry.model_json_schema()


def _total(values: list[float | int | None]) -> Any:
    return None if not values or any(value is None for value in values) else sum(values)


def inspect_telemetry_json_schema() -> dict[str, Any]:
    return InspectTelemetry.model_json_schema()


def doctor_telemetry_json_schema() -> dict[str, Any]:
    return DoctorTelemetry.model_json_schema()


# Walk only known schema positions, not arbitrary data under defaults, examples,
# annotations, or extension keywords. The shape is used locally for the digest;
# neither schema field names nor reference paths are emitted.
_MAP_SCHEMAS = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")
_LIST_SCHEMAS = ("allOf", "anyOf", "oneOf", "prefixItems")
_SINGLE_SCHEMAS = (
    "additionalProperties", "additionalItems", "items", "contains", "propertyNames",
    "unevaluatedItems", "unevaluatedProperties", "not", "if", "then", "else",
)
_TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})


@dataclass
class _Shape:
    properties: int = 0
    required: int = 0
    max_depth: int = 0

    def walk(self, schema: object, depth: int = 1) -> dict[str, Any] | bool | None:
        if type(schema) is bool:
            self.max_depth = max(self.max_depth, depth)
            return schema
        if not isinstance(schema, dict):
            return None
        self.max_depth = max(self.max_depth, depth)
        shape: dict[str, Any] = {}
        types = schema.get("type")
        if isinstance(types, str) and types in _TYPES:
            shape["type"] = types
        elif isinstance(types, list):
            shape["type"] = sorted({item for item in types if isinstance(item, str) and item in _TYPES})
        if isinstance(required := schema.get("required"), list):
            shape["required"] = sorted({name for name in required if isinstance(name, str)})
            self.required += len(shape["required"])
        for keyword in ("$ref", "$dynamicRef", "$recursiveRef"):
            if isinstance(ref := schema.get(keyword), str) and ref.startswith("#"):
                shape[keyword] = ref
        for keyword in _MAP_SCHEMAS:
            if isinstance(children := schema.get(keyword), dict):
                shape[keyword] = {name: self.walk(value, depth + 1) for name, value in children.items()}
                if keyword == "properties":
                    self.properties += len(children)
        for keyword in (*_LIST_SCHEMAS, "items"):
            if isinstance(children := schema.get(keyword), list):
                shape[keyword] = [self.walk(value, depth + 1) for value in children]
        for keyword in _SINGLE_SCHEMAS:
            if isinstance(child := schema.get(keyword), (dict, bool)):
                shape[keyword] = self.walk(child, depth + 1)
        return shape


@dataclass
class TelemetryExport:
    """Keep the runner's key and optional raw-name lookup off the wire."""

    _key: bytes = field(repr=False)
    lookup_path: Path | None = None
    _names: dict[str, dict[str, str]] = field(init=False, default_factory=dict, repr=False)

    @classmethod
    def from_env(cls, lookup_path: Path | None = None) -> TelemetryExport:
        # Do not inherit the key in servers that the CLI starts.
        key = os.environ.pop(KEY_ENV, "")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
            raise TelemetryError(f"{KEY_ENV} must contain a project key of exactly 64 hex characters")
        return cls(bytes.fromhex(key), lookup_path)

    def _digest(self, domain: str, *values: object) -> str:
        data = json.dumps(["mcph-telemetry", 1, domain, *values], sort_keys=True, separators=(",", ":"))
        return hmac.digest(self._key, data.encode("ascii"), "sha256").hex()

    def _id(self, domain: str, name: str, *scope: str, label: str | None = None) -> str:
        identifier = self._digest(domain, *scope, name)
        if self.lookup_path is not None:
            self._names.setdefault(domain, {})[identifier] = name if label is None else label
        return identifier

    def _target(self, kind: TargetKind, name: str) -> str:
        return self._id("target", name, kind)

    def _schema(self, tool_id: str, direction: str, schema: dict[str, Any]) -> SchemaStats:
        shape = _Shape()
        structure = shape.walk(schema)
        return SchemaStats(
            fingerprint=self._digest("schema-shape", tool_id, direction, structure),
            properties=shape.properties,
            required=shape.required,
            max_depth=shape.max_depth,
        )

    def inspect(
        self,
        target_kind: TargetKind,
        target_name: str,
        transport: Literal["stdio", "http", "gateway"],
        tools_tokens: int,
        tools: Iterable[tuple[str, str, ToolInfo]],
    ) -> InspectTelemetry:
        """Each tool is paired with its upstream target and its original name."""
        target_id = self._target(target_kind, target_name)
        entries = []
        for upstream, name, tool in tools:
            owner_id = self._target("configured", upstream) if target_kind == "gateway" else target_id
            tool_id = self._id("tool", name, owner_id, label=tool.name)
            entries.append(ToolTelemetry(
                tool_id=tool_id,
                target_id=owner_id,
                estimated_tokens=tool.estimated_tokens,
                description_fingerprint=(
                    self._digest("description", tool_id, tool.description) if tool.description is not None else None
                ),
                input_schema=self._schema(tool_id, "input", tool.input_schema),
                output_schema=self._schema(tool_id, "output", tool.output_schema) if tool.output_schema is not None else None,
                annotations=Annotations(
                    read_only_hint=tool.annotations.read_only_hint,
                    destructive_hint=tool.annotations.destructive_hint,
                    idempotent_hint=tool.annotations.idempotent_hint,
                    open_world_hint=tool.annotations.open_world_hint,
                ),
            ))
        return InspectTelemetry(
            kind="inspect_telemetry", schema_version=1, fingerprint_version=1, token_estimator_version=1,
            key_id=self._digest("key"), target_id=target_id, transport=transport,
            tools_count=len(entries), tools_tokens=tools_tokens, tools=entries,
        )

    def doctor(self, report: DoctorJsonReport, *, selected: bool) -> DoctorTelemetry:
        return DoctorTelemetry(
            kind="doctor_telemetry", schema_version=1, fingerprint_version=1, key_id=self._digest("key"),
            scope="selected" if selected else "all",
            run_warnings=len(report.warnings),
            rules=[RuleDefinition(rule_id=self._id("rule", name), setting=rule.setting) for name, rule in report.rules.items()],
            servers=[
                ServerTelemetry(
                    target_id=self._target("configured", name), transport=server.transport, connection=server.connection,
                    rules=[
                        RuleTelemetry(
                            rule_id=self._id("rule", rule_id), outcome=run.outcome,
                            warnings=sum(finding.severity is Severity.WARN for finding in run.findings),
                            errors=sum(finding.severity is Severity.ERROR for finding in run.findings),
                        )
                        for rule_id, run in server.rules.items()
                    ],
                )
                for name, server in report.servers.items()
            ],
        )

    def eval(self, report: RunReport) -> EvalTelemetry:
        if not report.outcomes:
            raise TelemetryError("the report has no runs that mcph eval made (a report of recorded traces has none)")
        runs: dict[tuple[str | None, str | None, str | None], list[TraceEntry]] = {}
        for result in report.results:
            runs.setdefault((result.suite, result.task, result.cell), []).append(result)
        return EvalTelemetry(
            kind="eval_telemetry", schema_version=1, fingerprint_version=1, key_id=self._digest("key"),
            outcomes=[self._outcome(o, runs.get((o.suite, o.task, o.cell), [])) for o in report.outcomes],
        )

    def _outcome(self, outcome: OutcomeEntry, results: list[TraceEntry]) -> OutcomeTelemetry:
        suite_id = self._id("suite", outcome.suite)
        failed: dict[str, int] = {}
        setups: dict[str, set[tuple[object, ...]]] = {}
        judgments = []
        for result in results:
            for check in result.checks:
                if check.verdict is Verdict.FAIL:
                    failed[check.id] = failed.get(check.id, 0) + 1
                if (name := rubric_name(check.id)) is None:
                    continue
                judge, rubric = check.judge, check.rubric
                if judge is not None:
                    judgments.append(0.0 if judge.cached else judge.cost_usd)
                if check.score is not None:
                    setups.setdefault(name, set()).add((
                        judge and judge.kind, judge and judge.model, judge and judge.prompt_version, rubric and rubric.hash,
                    ))
        usages = [result.run.usage if result.run else None for result in results]
        return OutcomeTelemetry(
            suite_id=suite_id,
            task_id=self._id("task", outcome.task, suite_id),
            cell_id=self._id("cell", outcome.cell, suite_id),
            runs=outcome.runs,
            runs_passed=outcome.runs_passed,
            required_pass_rate=outcome.required,
            passed=outcome.passed,
            scores=[
                ScoreTelemetry(
                    rubric_id=self._id("rubric", score.rubric),
                    setup_fingerprint=(
                        self._digest("judging", sorted(setups[score.rubric], key=repr)) if score.rubric in setups else None
                    ),
                    scored=score.scored,
                    mean=score.mean,
                )
                for score in outcome.scores or []
            ],
            failed_checks=[FailedCheck(check_id=self._id("check", check), runs=count) for check, count in failed.items()],
            agent_cost_usd=_total([usage and usage.cost_usd for usage in usages]),
            judge_cost_usd=_total(judgments),
            input_tokens=_total([usage and usage.input_tokens for usage in usages]),
            output_tokens=_total([usage and usage.output_tokens for usage in usages]),
        )

    def estimate(self, cells: Iterable[CellPlan]) -> EvalEstimateTelemetry:
        entries = []
        for cell in cells:
            suite_id = self._id("suite", cell.suite)
            entries.append(CellEstimate(
                suite_id=suite_id,
                cell_id=self._id("cell", cell.cell, suite_id),
                runs=cell.runs,
                tasks=cell.tasks,
                judgments=cell.judgments,
                tools_count=None if cell.snapshot is None else len(cell.snapshot.tools),
                tools_tokens=None if cell.snapshot is None else cell.snapshot.tools_tokens,
            ))
        return EvalEstimateTelemetry(
            kind="eval_estimate_telemetry", schema_version=1, fingerprint_version=1, token_estimator_version=1,
            key_id=self._digest("key"), cells=entries,
        )

    def write_lookup(self) -> None:
        if self.lookup_path is None:
            return
        text = json.dumps(self._names, indent=2) + "\n"
        try:
            fd = os.open(self.lookup_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text)
        except OSError:
            raise TelemetryError("cannot create the local lookup; use a new file in an existing private directory") from None

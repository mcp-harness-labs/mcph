"""Versioned Doctor diagnostics and comparisons without a live server or config."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from mcph.config import Config, RuleSetting
from mcph.doctor import DoctorReport, ServerReport
from mcph.extensions import LoadedPack
from mcph.rules import Outcome, Severity

SchemaVersion = Literal[1]
SCHEMA_VERSION: SchemaVersion = 1
Connection = Literal["ok", "failed", "timeout"]


class _ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RuleDefinition(_ReportModel):
    setting: RuleSetting
    pack: str
    pack_version: str


class ReportFinding(_ReportModel):
    severity: Severity
    message: str


class RuleRun(_ReportModel):
    outcome: Outcome
    reason: str | None
    findings: list[ReportFinding]

    @model_validator(mode="after")
    def _check_outcome(self) -> "RuleRun":
        if self.outcome is not Outcome.RAN and self.findings:
            raise ValueError("only a rule that ran can have findings")
        if (self.reason is not None) != (self.outcome is Outcome.SKIPPED):
            raise ValueError("a skip reason is required for skipped rules only")
        return self


class ServerRun(_ReportModel):
    transport: Literal["stdio", "http"]
    connection: Connection
    rules: dict[str, RuleRun]
    """Results keyed by rule ID; rules not applicable to this server are absent."""


class DoctorJsonReport(_ReportModel):
    schema_version: SchemaVersion
    rules: dict[str, RuleDefinition]
    """All loaded rules keyed by ID, whether or not they apply to any server."""
    servers: dict[str, ServerRun]
    """Server runs keyed by configured server name."""
    warnings: list[str]

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, version: object) -> object:
        # Pydantic's integer Literal also accepts equal floats and booleans.
        if type(version) is not int:
            raise ValueError("schema_version must be an integer")
        return version


def doctor_report_json_schema() -> dict[str, Any]:
    return DoctorJsonReport.model_json_schema()


def _connection(server: ServerReport) -> Connection:
    if server.error is not None:
        return "timeout" if server.error.timed_out else "failed"
    return "ok"


def build_doctor_json_report(
    report: DoctorReport, config: Config, packs: Iterable[LoadedPack]
) -> DoctorJsonReport:
    """Project only the diagnostic fields; do not serialize config or raw server data."""
    transports = {server.name: server.transport for server in config.servers}
    settings = config.doctor.rules
    return DoctorJsonReport(
        schema_version=SCHEMA_VERSION,
        rules={
            rule.id: RuleDefinition(
                setting=settings.get(rule.id, rule.severity.value),
                pack=pack.manifest.name,
                pack_version=pack.manifest.version,
            )
            for pack in packs
            for rule in pack.rules
        },
        servers={
            server.name: ServerRun(
                transport=transports[server.name],
                connection=_connection(server),
                rules={
                    result.rule_id: RuleRun(
                        outcome=result.outcome,
                        reason=result.reason if result.outcome is Outcome.SKIPPED else None,
                        findings=[
                            ReportFinding(
                                severity=finding.severity,
                                message="the rule failed" if finding.internal_error else finding.message,
                            )
                            for finding in result.findings
                        ],
                    )
                    for result in server.rules
                },
            )
            for server in report.servers
        },
        warnings=list(report.warnings),
    )


class DoctorReportError(ValueError):
    """A saved report could not be read or did not follow a supported schema."""


def read_doctor_json_report(path: Path) -> DoctorJsonReport:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DoctorReportError(f"cannot read {str(path)!r}: {exc.strerror}") from None
    try:
        return DoctorJsonReport.model_validate_json(raw)
    except ValidationError:
        # Do not echo data from an invalid report into the error output.
        raise DoctorReportError(
            f"{str(path)!r} is not a valid Doctor JSON report (expected schema_version {SCHEMA_VERSION})"
        ) from None


def _inventory_changes(
    base: dict[str, RuleDefinition], head: dict[str, RuleDefinition]
) -> list[str]:
    lines = []
    for rule_id in sorted(base.keys() | head.keys()):
        old, new = base.get(rule_id), head.get(rule_id)
        label = repr(rule_id)
        if old is None:
            lines.append(f"  {label}: added")
        elif new is None:
            lines.append(f"  {label}: removed")
        else:
            if old.setting != new.setting:
                lines.append(f"  {label}: setting {old.setting} -> {new.setting} (severity policy changed)")
            if (old.pack, old.pack_version) != (new.pack, new.pack_version):
                lines.append(
                    f"  {label}: pack {old.pack!r} {old.pack_version!r} -> "
                    f"{new.pack!r} {new.pack_version!r} (rule behavior may differ)"
                )
    return lines


def _outcome(result: RuleRun) -> str:
    if result.outcome is Outcome.OFF:
        return "off"
    if result.outcome is Outcome.SKIPPED:
        return f"skipped ({result.reason!r})"
    warnings = sum(f.severity is Severity.WARN for f in result.findings)
    return f"ran ({warnings} warn, {len(result.findings) - warnings} error)"


def _findings(result: RuleRun) -> list[tuple[Severity, str]]:
    return sorted((f.severity, f.message) for f in result.findings)


def _server_changes(base: ServerRun, head: ServerRun) -> list[str]:
    lines = []
    if base.transport != head.transport:
        lines.append(f"  Transport: {base.transport} -> {head.transport}")
    if base.connection != head.connection:
        lines.append(f"  Connection: {base.connection} -> {head.connection}")
    for rule_id in sorted(base.rules.keys() | head.rules.keys()):
        old, new = base.rules.get(rule_id), head.rules.get(rule_id)
        label = repr(rule_id)
        if old is None:
            assert new is not None
            lines.append(f"  {label}: added ({_outcome(new)})")
        elif new is None:
            lines.append(f"  {label}: removed (was {_outcome(old)})")
        else:
            before, after = _outcome(old), _outcome(new)
            base_findings, head_findings = _findings(old), _findings(new)
            if before != after:
                lines.append(f"  {label}: {before} -> {after}")
            elif base_findings != head_findings:
                lines.append(f"  {label}: finding details changed; counts unchanged ({after})")
            else:
                continue
            for side, findings in (("BASE", base_findings), ("HEAD", head_findings)):
                lines.extend(f"    {side} {severity}: {message!r}" for severity, message in findings)
    return lines


def format_doctor_diff(base: DoctorJsonReport, head: DoctorJsonReport) -> str:
    """Compare rule-level outcomes, without treating messages as finding identities."""
    sections = []
    if inventory := _inventory_changes(base.rules, head.rules):
        sections.append("\n".join(["Effective rules:", *inventory]))
    for name in sorted(base.servers.keys() | head.servers.keys()):
        old, new = base.servers.get(name), head.servers.get(name)
        label = f"Server {name!r}"
        if old is None:
            assert new is not None
            sections.append(f"{label}: added ({new.transport}, connection {new.connection})")
        elif new is None:
            sections.append(f"{label}: removed ({old.transport}, connection {old.connection})")
        elif changes := _server_changes(old, new):
            sections.append("\n".join([f"{label}:", *changes]))
    old_warnings, new_warnings = set(base.warnings), set(head.warnings)
    warnings = [f"  Added: {text!r}" for text in sorted(new_warnings - old_warnings)]
    warnings.extend(f"  Removed: {text!r}" for text in sorted(old_warnings - new_warnings))
    if warnings:
        sections.append("\n".join(["Run warnings:", *warnings]))
    return "\n\n".join(sections) if sections else "No Doctor diagnostic changes."

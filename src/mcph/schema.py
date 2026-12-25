"""JSON Schemas of mcph configuration, suite files, pack manifests, trace events, and eval reports."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcph import DOCS_URL
from mcph.config import config_json_schema
from mcph.doctor_report import doctor_report_json_schema
from mcph.eval.diff_json import eval_diff_json_schema
from mcph.eval.json_report import report_json_schema
from mcph.eval.suite import suite_json_schema
from mcph.extensions.pack import pack_manifest_json_schema
from mcph.inspect import inspect_diff_json_schema, inspect_snapshot_json_schema
from mcph.telemetry import (
    doctor_telemetry_json_schema,
    eval_estimate_telemetry_json_schema,
    eval_telemetry_json_schema,
    inspect_telemetry_json_schema,
)
from mcph.tool_examples import examples_json_schema
from mcph.trace.schema import event_json_schema

SCHEMA_BASE_URL = f"{DOCS_URL}/schemas"
MCPH_SCHEMA_URL = f"{SCHEMA_BASE_URL}/mcph.schema.json"
MCPH_PACK_SCHEMA_URL = f"{SCHEMA_BASE_URL}/mcph-pack.schema.json"
EVAL_SUITE_SCHEMA_URL = f"{SCHEMA_BASE_URL}/eval-suite.schema.json"
TRACE_EVENT_SCHEMA_URL = f"{SCHEMA_BASE_URL}/trace-event.schema.json"
RUN_REPORT_SCHEMA_URL = f"{SCHEMA_BASE_URL}/run-report.schema.json"
EVAL_REPORT_DIFF_SCHEMA_URL = f"{SCHEMA_BASE_URL}/eval-report-diff.schema.json"
INSPECT_SNAPSHOT_SCHEMA_URL = f"{SCHEMA_BASE_URL}/inspect-snapshot.schema.json"
INSPECT_DIFF_SCHEMA_URL = f"{SCHEMA_BASE_URL}/inspect-diff.schema.json"
DOCTOR_REPORT_SCHEMA_URL = f"{SCHEMA_BASE_URL}/doctor-report.schema.json"
TOOL_EXAMPLES_SCHEMA_URL = f"{SCHEMA_BASE_URL}/tool-examples.schema.json"

SCHEMAS: dict[str, Callable[[], dict[str, Any]]] = {
    "mcph.schema.json": config_json_schema,
    "mcph-pack.schema.json": pack_manifest_json_schema,
    "eval-suite.schema.json": suite_json_schema,
    "tool-examples.schema.json": examples_json_schema,
    "trace-event.schema.json": event_json_schema,
    "run-report.schema.json": report_json_schema,
    "eval-report-diff.schema.json": eval_diff_json_schema,
    "inspect-snapshot.schema.json": inspect_snapshot_json_schema,
    "inspect-diff.schema.json": inspect_diff_json_schema,
    "doctor-report.schema.json": doctor_report_json_schema,
    "inspect-telemetry.schema.json": inspect_telemetry_json_schema,
    "doctor-telemetry.schema.json": doctor_telemetry_json_schema,
    "eval-telemetry.schema.json": eval_telemetry_json_schema,
    "eval-estimate-telemetry.schema.json": eval_estimate_telemetry_json_schema,
}


def generate_schemas() -> dict[str, dict[str, Any]]:
    """Generate all JSON Schemas mapped by filename."""
    return {name: getter() for name, getter in SCHEMAS.items()}


def update_schemas(schemas_dir: Path) -> None:
    """Write all JSON Schemas to disk."""
    import json

    schemas_dir.mkdir(parents=True, exist_ok=True)
    for filename, schema in generate_schemas().items():
        path = schemas_dir / filename
        path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[2]
    update_schemas(repo_root / "schemas")
    print(f"Updated {len(SCHEMAS)} schema files in schemas/")

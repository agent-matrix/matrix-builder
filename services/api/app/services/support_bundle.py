"""Offline support build. No object storage, credentials, runs or publication."""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime

from app.schemas.gitpilot import GitPilotRunRequest
from app.utils.hashing import sha256_bytes


def encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


@dataclass(frozen=True)
class Artifact:
    manifest: bytes
    archive: bytes

    @property
    def reference(self) -> dict[str, str]:
        return {"manifest_digest": sha256_bytes(self.manifest), "archive_digest": sha256_bytes(self.archive)}


def _archive(entries: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, payload in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, payload)
    return output.getvalue()


def _audit(at: str, signature: str) -> dict:
    if (not isinstance(at, str) or datetime.fromisoformat(at).utcoffset() is None
            or not isinstance(signature, str) or not re.fullmatch(r"[a-zA-Z0-9._:/+=-]{1,2048}", signature)):
        raise ValueError("expected an aware review time and a detached signature reference")
    return {"at": at, "signature_ref": signature}


def build(export: dict, *, review: dict, at: str, signature_ref: str) -> Artifact:
    """Rebuild the approved design with the trusted, locally installed LM-023/024 adapters."""
    from matrix_designer.support import SupportBrief, draft, reviewed_export
    from solution_manifest import require_review

    fields = {"state", "manifest", "brief", "clarifications", "coverage", "builder", "bundle"}
    if not isinstance(export, dict) or set(export) != fields:
        raise ValueError("missing or unsupported support export fields")
    # Snapshot all inputs before comparing or producing bytes.
    source = encode(export)
    record = json.loads(source)
    trusted = json.loads(encode(review))
    audit = _audit(at, signature_ref)
    binding = require_review(record["manifest"], trusted_review=trusted["solution"])
    brief = dict(record["brief"])
    brief["outcomes"] = tuple(brief["outcomes"])
    rebuilt = reviewed_export(draft(SupportBrief(**brief), record["manifest"]), review=trusted)
    if encode(rebuilt) != source:
        raise ValueError("design, task scope or acceptance differs from review")

    solution = record["manifest"]
    design = record["bundle"]
    tasks = []
    for case, batch in zip(solution["acceptance_cases"], record["builder"]["mb_next_sequence"], strict=True):
        mapping = record["coverage"][case["id"]]
        request = GitPilotRunRequest(
            task_id=batch["batch_id"], project_name=solution["solution_id"],
            allowed_files=batch["allowed_files"],
            validation_commands=["python -m pytest -q " + mapping["test"]], mode="ask",
        )
        tasks.append({
            "request": request.model_dump(mode="json"), "depends_on": batch["depends_on"],
            "acceptance_id": case["id"], "test": mapping["test"], "tool_id": mapping["tool_id"],
        })

    manifest = encode({
        "schema": "matrix.support.bundle/v1", "bundle_id": "support-" + sha256_bytes(source)[7:],
        "design_id": design["design_id"], "design_digest": trusted["design_digest"],
        "solution_revision": binding["revision"], "standards": solution["pack"],
        "data_boundary": solution["data_boundary"], "allowed_files": solution["allowed_files"],
        "tasks": tasks, "rollback_owner": solution["rollback_owner"],
        "rollback": "discard candidate and retain the prior reviewed reference",
        "cost_ceiling": brief["cost_ceiling"],
    })
    return Artifact(manifest, _archive({
        "manifest.json": manifest, "design.json": source,
        "review.json": encode({"binding": trusted, **audit}),
    }))


def check_handoff(artifact: Artifact, *, expected: dict, importer, validate) -> dict:
    """Require two independent offline reports bound to the exact approved archive."""
    if artifact.reference != expected:
        raise ValueError("artifact differs from approved reference")
    body = json.loads(artifact.manifest)
    scope = {
        "reference": artifact.reference, "design_id": body["design_id"],
        "solution_revision": body["solution_revision"], "tasks": body["tasks"],
        "allowed_files": body["allowed_files"],
    }
    for name, port in (("import", importer), ("validation", validate)):
        expected_report = encode({"check": name, "passed": True, **scope})
        report = port(artifact)
        if encode(report) != expected_report:
            raise ValueError(f"missing or mismatched {name} report")
    return {"reviewable": True, "reference": artifact.reference}

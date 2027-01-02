import io
import json
import os
import zipfile
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.services.support_bundle import Artifact, build, check_handoff, encode

AUDIT = {"at": "2030-01-01T00:00:00Z", "signature_ref": "fixture:detached-01"}


@pytest.fixture
def inputs(monkeypatch):
    if not os.getenv("MATRIX_DEFINITIONS"):
        pytest.skip("requires reviewed Designer and Definitions worktrees")
    root = Path(os.environ["MATRIX_DEFINITIONS"])
    monkeypatch.syspath_prepend(str(root / "tools"))
    from matrix_designer.support import OUTCOMES, SupportBrief, draft, reviewed_export
    from solution_manifest import load_solution

    brief = SupportBrief("support-assistant", OUTCOMES, "tenant-example", "none", "support-v1", "fixture-reader", 0)
    example = load_solution(root / "examples/schemas/valid/solution-manifest-v1.json")
    row = draft(brief, example)
    review = {"design_digest": row["bundle"]["provenance"]["design_digest"], "solution": {
        "solution_id": "support-assistant", "decision": "approved", "ref": "fixture:support-001",
        "revision": "sha256:18bfec6295e870d71f3e73a8a8d6f27156be28c8610d075c358682f7a2d48cb1",
    }}
    export = reviewed_export(row, review=review)
    return export, review


def test_stable_manifest_and_verbatim_review(inputs):
    export, review = inputs
    a = build(export, review=review, **AUDIT)
    b = build(deepcopy(export), review=review, **AUDIT)
    assert a == b
    c = build(export, review=review, **dict(AUDIT, at="2030-01-02T00:00:00Z"))
    assert a.manifest == c.manifest and a.archive != c.archive
    assert a.reference["manifest_digest"] != a.reference["archive_digest"]
    with zipfile.ZipFile(io.BytesIO(a.archive)) as archive:
        assert archive.namelist() == ["design.json", "manifest.json", "review.json"]
        assert archive.read("manifest.json") == a.manifest
        assert json.loads(archive.read("review.json")) == {"binding": review, **AUDIT}
        assert archive.read("design.json") == encode(export)
    export["manifest"]["tools"].clear()
    assert a.archive == b.archive


@pytest.mark.parametrize("change", ["file", "test", "tool", "review", "extra", "input"])
def test_widened_or_replaced_inputs_fail(inputs, change):
    export, review = inputs
    if change == "file":
        export["builder"]["mb_next_sequence"][0]["allowed_files"].append("../other")
    if change == "test":
        export["coverage"]["ticket-summary"]["test"] = ""
    if change == "tool":
        export["manifest"]["tools"][0]["id"] = "send"
    if change == "review":
        review["design_digest"] = "old"
    if change == "extra":
        export["start_run"] = True
    if change == "input":
        export["bundle"]["source"]["idea"] = "replace"
    with pytest.raises(ValueError):
        build(export, review=review, **AUDIT)


def test_missing_report_or_mutated_archive_blocks():
    artifact = Artifact(encode({"design_id": "one", "solution_revision": "a",
                                "tasks": ["one"], "allowed_files": ["test.py"]}), b"fixture")
    port = Mock(return_value=None)
    with pytest.raises(ValueError, match="artifact"):
        check_handoff(replace(artifact, archive=b"other"), expected=artifact.reference, importer=port, validate=port)
    port.assert_not_called()
    with pytest.raises(ValueError, match="import"):
        check_handoff(artifact, expected=artifact.reference, importer=port, validate=port)
    port.assert_called_once()


def test_independent_offline_routes(inputs):
    export, review = inputs
    artifact = build(export, review=review, **AUDIT)
    expected = artifact.reference

    def receipt(item, name):
        body = json.loads(item.manifest)
        assert [x["acceptance_id"] for x in body["tasks"]] == ["policy-citation", "ticket-summary"]
        for task in body["tasks"]:
            assert task["request"]["allowed_files"] == ["src/support.py", "tests/test_support.py"]
            assert task["request"]["mode"] == "ask"
        return {"check": name, "passed": True, "reference": item.reference,
                **{k: body[k] for k in ("design_id", "solution_revision", "tasks", "allowed_files")}}

    def consume(item):
        return receipt(item, "import")

    with pytest.raises(ValueError, match="validation"):
        check_handoff(artifact, expected=expected, importer=consume, validate=lambda _: None)
    validation = Mock(side_effect=lambda item: receipt(item, "validation"))
    result = check_handoff(artifact, expected=expected, importer=consume, validate=validation)
    assert result == {"reviewable": True, "reference": expected}
    validation.assert_called_once_with(artifact)

"""Check final threat-model references against source and captured passing results.

This validates documentation evidence, not application behavior. Runtime security
results remain scoped to the implementation commit recorded in the model.
"""

import ast
import json
import re
from html import unescape
from pathlib import Path
from xml.etree import ElementTree

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "docs" / "threat_model"


def definitions(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
    }


def validate():
    trace = json.loads((MODEL / "traceability.json").read_text(encoding="utf-8"))
    inventory = json.loads((MODEL / "endpoint_inventory.json").read_text(encoding="utf-8"))
    document = unescape((MODEL / "Marketplace_Threat_Model_v2.html").read_text(encoding="utf-8"))
    document = document.replace("<wbr>", "")  # Line-break hints inside long code references.
    expected_ids = {f"T{number:02}" for number in range(1, 28)} | {"T40", "T41", "T42", "T43"}
    assert {row["id"] for row in trace["rows"]} == expected_ids
    assert len(trace["rows"]) == len(expected_ids)
    assert inventory["baseline"] == trace["baseline"]
    assert document.count(trace["baseline"]) == 1, "Record the shared baseline once in the model"
    assert re.fullmatch(r"[a-f0-9]{40}", trace["baseline"])
    for section in range(1, 13):
        assert f'id="s{section}"' in document

    passing = {}
    evidence = MODEL / trace["evidence"]
    for name, expected_count in trace["test_counts"].items():
        result = ElementTree.parse(evidence / name).getroot()
        cases = list(result.iter("testcase"))
        assert len(cases) == expected_count, name
        for case in cases:
            assert not any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
            module = case.attrib["classname"].replace(".", "/") + ".py"
            name = case.attrib["name"].split("[", 1)[0]
            reference = f"{module}::{name}"
            passing[reference] = passing.get(reference, 0) + 1

    references = 0
    for row in trace["rows"]:
        assert f'id="{row["id"]}"' in document
        for field in ("title", "owners", "control", "coverage", "residual", "status"):
            assert row[field] in document, f"{row['id']} {field} differs between JSON and HTML"
        for location in row["code"]:
            file, _, function = location.partition("::")
            source = ROOT / file
            assert source.exists(), location
            if function:
                assert function in definitions(source), location
        for reference in row["tests"]:
            file, function = reference.split("::")
            assert function in definitions(ROOT / file), reference
            assert passing[reference] == row["passing_cases"][reference], reference
            assert reference in document, reference
            references += 1
        # Tests added after the archived run: named in the model and present in source.
        for reference in row.get("ci_tests", []):
            file, function = reference.split("::")
            assert function in definitions(ROOT / file), reference
            assert reference in document, reference

    spec = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text(encoding="utf-8"))
    policy = yaml.safe_load((ROOT / "config/authorization.yaml").read_text(encoding="utf-8"))
    operations = []
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete", "head", "options"}:
                continue
            action = operation.get("x-action", "—")
            operations.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "service": operation["x-service"],
                    "action": action,
                    "policies": policy["actions"].get(action, {}).get("policies", []),
                    "owner": operation["x-owner"],
                    "status": operation["x-status"],
                }
            )
    assert inventory["operations"] == operations, "Endpoint inventory differs from OpenAPI/policy"
    for operation in operations:
        assert f"{operation['method']} {operation['path']}" in document
    finance = next(row for row in trace["rows"] if row["id"] == "T07")
    assert any("rechecks_the_locked_finance_actor" in test for test in finance.get("ci_tests", []))
    assert "manual reconciliation" in document
    print(
        f"Validated {len(expected_ids)} threats, {references} test references and {len(operations)} operations."
    )


if __name__ == "__main__":
    validate()

#!/usr/bin/env python3
"""Validate the autonomous-goal-compiler package's deterministic invariants.

This proves package shape and cross-surface parity. It does not prove activation,
mode-selection judgment, instruction following, or generated-goal quality.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


REQUIRED_FILES = [
    "SKILL.md",
    "agents/openai.yaml",
    "references/compiler-contract.json",
    "references/context-performance-protocol.md",
    "references/goal-template.md",
    "references/integration-playbook.md",
    "references/review-council-prompts.md",
    "references/review-rubric.md",
    "references/state-template.yaml",
    "evals/README.md",
    "evals/activation-cases.json",
    "evals/cases.json",
    "scripts/validate_compiler_package.py",
    "scripts/validate_compiled_goal.py",
    "scripts/test_goal_compiler.py"
]

LINKED_FROM_SKILL = [
    "references/compiler-contract.json",
    "references/context-performance-protocol.md",
    "references/goal-template.md",
    "references/integration-playbook.md",
    "references/review-council-prompts.md",
    "references/review-rubric.md",
    "references/state-template.yaml",
    "evals/README.md",
    "evals/activation-cases.json"
]

EXPECTED_MODES = ["compact", "standard", "full"]
EXPECTED_PREREQUISITES = ["immediate", "deferred", "conditional"]
EXPECTED_ACTIVATION_CONTRACT = {
    "contract_id": "autonomous-goal-compiler/activation-cases",
    "contract_version": "1.1.0",
}
EXPECTED_RECEIPT_FIELDS = [
    "activation_id",
    "stage_id",
    "required_skills",
    "resolved_skills",
    "loaded_skill_instructions",
    "exact_prompt_skill_tokens",
    "status"
]


def load_json(path: Path, errors: list[str]) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path}: {exc}")
        return None


def parse_frontmatter(text: str, errors: list[str]) -> dict[str, str]:
    match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        errors.append("SKILL.md lacks delimited YAML frontmatter")
        return {}
    fields: dict[str, str] = {}
    for raw_line in match.group(1).splitlines():
        if not raw_line.strip():
            continue
        field_match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw_line)
        if not field_match:
            errors.append(f"unsupported frontmatter line: {raw_line}")
            continue
        fields[field_match.group(1)] = field_match.group(2).strip()
    return fields


def validate(package: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    posix_user_prefix = "/" + "Users" + "/"
    windows_user_pattern = re.compile(
        r"[A-Za-z]:\\\\" + "Users" + r"\\\\"
    )
    sibling_dependency = "../" + "autonomous-project-onboarding" + "/"

    for path in package.rglob("*"):
        if path.name == "__pycache__" or path.suffix == ".pyc":
            errors.append(f"generated cache must not ship in package: {path.relative_to(package)}")
        if path.is_file() and path.suffix in {".md", ".yaml", ".json", ".py"}:
            text = path.read_text(encoding="utf-8")
            if posix_user_prefix in text or windows_user_pattern.search(text):
                errors.append(f"host-specific user path in {path.relative_to(package)}")
            if sibling_dependency in text:
                errors.append(
                    f"undeclared sibling-package dependency in {path.relative_to(package)}"
                )

    for relative in REQUIRED_FILES:
        if not (package / relative).exists():
            errors.append(f"missing required package path: {relative}")

    skill_path = package / "SKILL.md"
    skill_text = skill_path.read_text(encoding="utf-8") if skill_path.is_file() else ""
    frontmatter = parse_frontmatter(skill_text, errors) if skill_text else {}
    if set(frontmatter) != {"name", "description"}:
        errors.append("SKILL.md frontmatter must contain only name and description")
    if frontmatter.get("name") != "autonomous-goal-compiler":
        errors.append("SKILL.md name must be autonomous-goal-compiler")
    description = frontmatter.get("description", "")
    if not description.startswith("Use when"):
        errors.append("SKILL.md description must be trigger-focused and start with 'Use when'")
    if len(description) > 700:
        errors.append("SKILL.md description exceeds the 700-character activation budget")
    if len(skill_text.splitlines()) > 250:
        errors.append("SKILL.md exceeds the 250-line progressive-disclosure budget")

    for relative in LINKED_FROM_SKILL:
        if f"`{relative}`" not in skill_text:
            errors.append(f"SKILL.md does not directly link {relative}")

    contract_path = package / "references/compiler-contract.json"
    contract = load_json(contract_path, errors) if contract_path.is_file() else None
    if isinstance(contract, dict):
        if contract.get("contract_id") != "autonomous-goal-compiler/compiler-contract":
            errors.append("unexpected compiler contract_id")
        if contract.get("mode_order") != EXPECTED_MODES:
            errors.append("contract mode_order must be compact, standard, full")
        if list(contract.get("modes", {})) != EXPECTED_MODES:
            errors.append("contract modes must exactly match mode_order")
        if contract.get("state_invariants") != {"active_task_count": 1}:
            errors.append("contract must require exactly one active state task")
        if contract.get("prerequisite_classes") != EXPECTED_PREREQUISITES:
            errors.append("contract prerequisite classes drifted")
        receipt = contract.get("activation_receipt", {})
        if receipt.get("fields") != EXPECTED_RECEIPT_FIELDS:
            errors.append("activation receipt fields drifted")
        if receipt.get("set_equality_fields") != EXPECTED_RECEIPT_FIELDS[2:6]:
            errors.append("activation receipt equality fields drifted")
        if receipt.get("status_values") != ["passed", "blocked"]:
            errors.append("activation receipt status values drifted")

    contract_anchor = "autonomous-goal-compiler/compiler-contract"
    for relative in [
        "SKILL.md",
        "references/goal-template.md",
        "references/state-template.yaml",
        "references/review-rubric.md"
    ]:
        path = package / relative
        if path.is_file() and contract_anchor not in path.read_text(encoding="utf-8"):
            errors.append(f"{relative} does not bind to the compiler contract")

    goal_template = package / "references/goal-template.md"
    if goal_template.is_file():
        template_text = goal_template.read_text(encoding="utf-8")
        for mode in EXPECTED_MODES:
            if f"Generation mode: `{mode}`" not in template_text:
                errors.append(f"goal template lacks an explicit {mode} shape")

    openai_yaml = package / "agents/openai.yaml"
    if openai_yaml.is_file():
        ui_text = openai_yaml.read_text(encoding="utf-8")
        if "$goalbuddy:goal-prep" in ui_text:
            errors.append("UI default prompt hard-codes unavailable $goalbuddy:goal-prep")
        if "$autonomous-goal-compiler" not in ui_text:
            errors.append("UI default prompt must explicitly invoke the compiler")

    cases_path = package / "evals/cases.json"
    cases = load_json(cases_path, errors) if cases_path.is_file() else None
    if isinstance(cases, dict):
        case_rows = cases.get("cases", [])
        if not isinstance(case_rows, list):
            errors.append("eval cases must be a list")
            case_rows = []
        case_ids = [
            case.get("id") for case in case_rows if isinstance(case, dict)
        ]
        expected_ids = [f"F{number:02d}" for number in range(1, 16)]
        if case_ids != expected_ids:
            errors.append("eval cases must contain ordered F01-F15 fixtures")
        expected_case_fields = {
            "id",
            "prompt",
            "expected_mode",
            "required_observations",
            "forbidden_observations"
        }
        for index, case in enumerate(case_rows):
            if not isinstance(case, dict):
                errors.append(f"eval case {index} must be an object")
                continue
            if set(case) != expected_case_fields:
                errors.append(f"eval case {case.get('id', index)} fields drifted")
            if case.get("expected_mode") not in EXPECTED_MODES:
                errors.append(f"eval case {case.get('id', index)} has an invalid mode")
            for field in ["required_observations", "forbidden_observations"]:
                value = case.get(field)
                if not isinstance(value, list) or not value:
                    errors.append(
                        f"eval case {case.get('id', index)} lacks {field}"
                    )

    activation_path = package / "evals/activation-cases.json"
    activation_cases = load_json(activation_path, errors) if activation_path.is_file() else None
    if isinstance(activation_cases, dict):
        for field, expected in EXPECTED_ACTIVATION_CONTRACT.items():
            if activation_cases.get(field) != expected:
                errors.append(f"activation cases {field} must be {expected}")
        rows = activation_cases.get("cases", [])
        if not isinstance(rows, list):
            errors.append("activation cases must be a list")
            rows = []
        expected_ids = [
            *[f"A{number:02d}" for number in range(1, 9)],
            *[f"N{number:02d}" for number in range(1, 9)]
        ]
        ids = [case.get("id") for case in rows if isinstance(case, dict)]
        if ids != expected_ids:
            errors.append("activation cases must contain ordered A01-A08 and N01-N08")
        for index, case in enumerate(rows):
            if not isinstance(case, dict):
                errors.append(f"activation case {index} must be an object")
                continue
            if set(case) != {"id", "prompt", "should_trigger", "reason"}:
                errors.append(f"activation case {case.get('id', index)} fields drifted")
            if not isinstance(case.get("should_trigger"), bool):
                errors.append(
                    f"activation case {case.get('id', index)} lacks boolean should_trigger"
                )
            case_id = case.get("id", "")
            expected_trigger = isinstance(case_id, str) and case_id.startswith("A")
            if case.get("should_trigger") is not expected_trigger:
                errors.append(
                    f"activation case {case_id or index} has wrong trigger polarity"
                )
            prompt = case.get("prompt")
            if not isinstance(prompt, str):
                errors.append(
                    f"activation case {case_id or index} prompt must be a string"
                )
                prompt = ""
            if not isinstance(case.get("reason"), str):
                errors.append(
                    f"activation case {case_id or index} reason must be a string"
                )
            if "$autonomous-goal-compiler" in prompt:
                errors.append(
                    f"activation case {case_id or index} contains an explicit skill token"
                )

    return {
        "status": "pass" if not errors else "fail",
        "proof_level": "static_contract",
        "package": str(package),
        "errors": errors,
        "warnings": warnings,
        "does_not_prove": [
            "runtime skill activation",
            "mode-selection judgment",
            "instruction-following chronology",
            "generated-goal usefulness"
        ]
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "package",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    result = validate(args.package.resolve())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

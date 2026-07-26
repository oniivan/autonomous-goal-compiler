#!/usr/bin/env python3
"""Validate structural invariants of an autonomous-goal-compiler output."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


PACKAGE = Path(__file__).resolve().parents[1]
CONTRACT_PATH = PACKAGE / "references" / "compiler-contract.json"


def load_object(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"{path}: expected a JSON object")
        return None
    return value


def validate_activation_receipt(
    receipt: dict[str, Any],
    contract: dict[str, Any],
    errors: list[str],
    worker_prompt: str | None
) -> None:
    receipt_contract = contract["activation_receipt"]
    fields = receipt_contract["fields"]
    if set(receipt) != set(fields):
        errors.append("activation receipt fields do not exactly match the contract")
        return
    if receipt["status"] not in receipt_contract["status_values"]:
        errors.append("activation receipt has an invalid status")
    sets: list[set[str]] = []
    for field in receipt_contract["set_equality_fields"]:
        value = receipt[field]
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            errors.append(f"activation receipt {field} must be a string list")
            return
        if len(value) != len(set(value)):
            errors.append(f"activation receipt {field} contains duplicate skill IDs")
        sets.append(set(value))
    equal = all(value == sets[0] for value in sets[1:])
    if receipt["status"] == "passed" and not equal:
        errors.append("passed activation receipt has unequal skill sets")
    if receipt["status"] == "blocked" and equal:
        errors.append("blocked activation receipt does not expose a set mismatch")
    if worker_prompt is None:
        errors.append("activation receipt validation requires the exact worker prompt")
    else:
        prompt_tokens = {
            token
            for token in re.findall(
                r"\$([A-Za-z0-9][A-Za-z0-9_.:-]*)", worker_prompt
            )
            if "-" in token or ":" in token or token in sets[3]
        }
        if prompt_tokens != sets[3]:
            errors.append("worker prompt skill tokens do not match the activation receipt")


def validate_amendment(
    amendment: dict[str, Any],
    contract: dict[str, Any],
    errors: list[str]
) -> None:
    amendment_contract = contract["manifest_amendment"]
    if set(amendment) != set(amendment_contract["fields"]):
        errors.append("manifest amendment fields do not exactly match the contract")
    if amendment.get("status") not in amendment_contract["status_values"]:
        errors.append("manifest amendment has an invalid status")
    unchanged = amendment.get("unchanged_boundaries")
    if not isinstance(unchanged, list) or not unchanged:
        errors.append("manifest amendment must preserve named unchanged boundaries")


def validate_completion(
    completion: dict[str, Any],
    contract: dict[str, Any],
    errors: list[str]
) -> None:
    completion_contract = contract["completion"]
    if set(completion) != set(completion_contract["required_fields"]):
        errors.append("completion receipt fields do not exactly match the contract")
    if completion.get("full_outcome_complete") is not completion_contract["complete_value"]:
        errors.append("completion receipt does not declare the contracted complete value")
    if not completion.get("owner_outcome_mapping"):
        errors.append("completion receipt lacks owner outcome mapping")
    if not completion.get("verification_evidence"):
        errors.append("completion receipt lacks verification evidence")


def validate(
    root: Path,
    mode: str,
    receipt_path: Path | None = None,
    worker_prompt_path: Path | None = None,
    amendment_path: Path | None = None,
    completion_path: Path | None = None
) -> dict[str, Any]:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    mode_contract = contract["modes"].get(mode)
    if mode_contract is None:
        errors.append(f"unknown generation mode: {mode}")
        return {"status": "fail", "proof_level": "structural_artifact", "errors": errors}

    for relative in mode_contract["required_artifacts"]:
        path = root / relative
        if relative.endswith("/"):
            if not path.is_dir():
                errors.append(f"missing required directory: {relative}")
        elif not path.is_file():
            errors.append(f"missing required artifact: {relative}")

    goal_path = root / "goal.md"
    if goal_path.is_file():
        goal_text = goal_path.read_text(encoding="utf-8")
        marker = re.search(r"^Generation mode:\s*`?([a-z]+)`?\s*$", goal_text, re.MULTILINE)
        if not marker or marker.group(1) != mode:
            errors.append(f"goal.md does not declare Generation mode: {mode}")
        headings = {
            match.group(1).strip()
            for match in re.finditer(r"^#{2,6}\s+(.+?)\s*$", goal_text, re.MULTILINE)
        }
        heading_matches = list(
            re.finditer(r"^#{2,6}\s+(.+?)\s*$", goal_text, re.MULTILINE)
        )
        for heading in mode_contract["required_goal_sections"]:
            if heading not in headings:
                errors.append(f"goal.md lacks required section: {heading}")
                continue
            heading_index = next(
                index
                for index, match in enumerate(heading_matches)
                if match.group(1).strip() == heading
            )
            body_end = (
                heading_matches[heading_index + 1].start()
                if heading_index + 1 < len(heading_matches)
                else len(goal_text)
            )
            body = goal_text[heading_matches[heading_index].end():body_end].strip()
            if len(re.sub(r"\s+", "", body)) < 12:
                errors.append(f"goal.md section is empty or too short: {heading}")
        placeholders = sorted(set(re.findall(r"<[A-Za-z][^>\n]{0,100}>", goal_text)))
        if placeholders:
            errors.append(
                "goal.md contains unresolved placeholders: " + ", ".join(placeholders)
            )

    if mode in {"standard", "full"}:
        state_path = root / "state.yaml"
        if state_path.is_file():
            state_text = state_path.read_text(encoding="utf-8")
            if contract["contract_id"] not in state_text:
                errors.append("state.yaml does not bind to the compiler contract")
            mode_pattern = re.compile(
                rf"^\s*generation_mode:\s*[\"']?{re.escape(mode)}[\"']?\s*$",
                re.MULTILINE
            )
            if not mode_pattern.search(state_text):
                errors.append(f"state.yaml does not declare generation_mode: {mode}")
            if "full_outcome_complete:" not in state_text:
                errors.append("state.yaml lacks full_outcome_complete")
            tasks_match = re.search(
                r"^tasks:\s*$\n(?P<body>.*?)(?=^[A-Za-z_][A-Za-z0-9_]*:\s*|\Z)",
                state_text,
                re.MULTILINE | re.DOTALL
            )
            active_count = 0
            if tasks_match:
                active_count = len(
                    re.findall(
                        r"^\s{4}status:\s*[\"']?active[\"']?\s*$",
                        tasks_match.group("body"),
                        re.MULTILINE
                    )
                )
            expected_active = contract["state_invariants"]["active_task_count"]
            if active_count != expected_active:
                errors.append(
                    f"state.yaml must contain exactly {expected_active} active task"
                )

    if receipt_path is not None:
        receipt = load_object(receipt_path, errors)
        if receipt is not None:
            worker_prompt = None
            if worker_prompt_path is not None:
                try:
                    worker_prompt = worker_prompt_path.read_text(encoding="utf-8")
                except OSError as exc:
                    errors.append(f"{worker_prompt_path}: {exc}")
            validate_activation_receipt(receipt, contract, errors, worker_prompt)
    elif worker_prompt_path is not None:
        errors.append("worker prompt was supplied without an activation receipt")

    if amendment_path is not None:
        amendment = load_object(amendment_path, errors)
        if amendment is not None:
            validate_amendment(amendment, contract, errors)

    if completion_path is not None:
        completion = load_object(completion_path, errors)
        if completion is not None:
            validate_completion(completion, contract, errors)

    return {
        "status": "pass" if not errors else "fail",
        "proof_level": "structural_artifact",
        "mode": mode,
        "root": str(root),
        "errors": errors,
        "does_not_prove": [
            "correct mode-selection judgment",
            "runtime activation chronology",
            "factual correctness",
            "owner usefulness"
        ]
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--mode", required=True, choices=["compact", "standard", "full"])
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--worker-prompt", type=Path)
    parser.add_argument("--amendment", type=Path)
    parser.add_argument("--completion", type=Path)
    args = parser.parse_args()
    result = validate(
        args.root.resolve(),
        args.mode,
        args.receipt.resolve() if args.receipt else None,
        args.worker_prompt.resolve() if args.worker_prompt else None,
        args.amendment.resolve() if args.amendment else None,
        args.completion.resolve() if args.completion else None
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

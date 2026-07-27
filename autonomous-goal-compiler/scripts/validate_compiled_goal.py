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
TEMPLATE_PATHS = [
    PACKAGE / "references" / "goal-template.md",
    PACKAGE / "references" / "state-template.yaml",
]
STATE_PARSER_PROFILE = (
    "package-local strict YAML subset; unsupported YAML features fail closed"
)
HTML_ELEMENT_NAMES = frozenset(
    """
    a abbr address area article aside audio b base bdi bdo blockquote body br button
    canvas caption cite code col colgroup data datalist dd del details dfn dialog div dl
    dt em embed fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 head header
    hgroup hr html i iframe img input ins kbd label legend li link main map mark menu meta
    meter nav noscript object ol optgroup option output p picture pre progress q rp rt ruby
    s samp script search section select slot small source span strong style sub summary sup
    table tbody td template textarea tfoot th thead time title tr track u ul var video wbr
    """.split()
)


class StateYamlError(ValueError):
    """Raised when state.yaml is outside the package's strict YAML profile."""


def operative_markdown(text: str) -> str:
    """Return visible Markdown with fenced blocks and HTML comments made inert."""
    output: list[str] = []
    fence_char: str | None = None
    fence_length = 0
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if fence_char is None:
            opening = re.match(r"^ {0,3}(`{3,}|~{3,})", content)
            if opening:
                fence = opening.group(1)
                fence_char = fence[0]
                fence_length = len(fence)
                output.append("\n" if line.endswith(("\n", "\r")) else "")
                continue
            output.append(line)
            continue
        closing = re.match(
            rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_length},}}\s*$",
            content,
        )
        if closing:
            fence_char = None
            fence_length = 0
        output.append("\n" if line.endswith(("\n", "\r")) else "")
    unfenced = "".join(output)
    return re.sub(
        r"<!--.*?-->",
        lambda match: "\n" * match.group(0).count("\n"),
        unfenced,
        flags=re.DOTALL,
    )


def template_placeholders() -> set[str]:
    markers: set[str] = set()
    for path in TEMPLATE_PATHS:
        try:
            markers.update(re.findall(r"<[^>\n]+>", path.read_text(encoding="utf-8")))
        except OSError:
            continue
    return markers


def unresolved_placeholders(text: str) -> list[str]:
    """Find template markers while allowing literal HTML/custom elements."""
    canonical = template_placeholders()
    unresolved: set[str] = set()
    for match in re.finditer(r"<[^>\n]{1,200}>", text):
        token = match.group(0)
        if token in canonical:
            unresolved.add(token)
            continue
        inner = token[1:-1].strip()
        tag = re.match(r"/?([a-z][a-z0-9-]*)\b", inner)
        if tag and (tag.group(1) in HTML_ELEMENT_NAMES or "-" in tag.group(1)):
            continue
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_./| -]*", inner):
            unresolved.add(token)
    return sorted(unresolved)


def strip_yaml_comment(raw: str, line_number: int) -> str:
    single_quoted = False
    double_quoted = False
    escaped = False
    index = 0
    while index < len(raw):
        char = raw[index]
        if double_quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                double_quoted = False
            index += 1
            continue
        if single_quoted:
            if char == "'":
                if index + 1 < len(raw) and raw[index + 1] == "'":
                    index += 2
                    continue
                single_quoted = False
            index += 1
            continue
        if char == '"':
            double_quoted = True
        elif char == "'":
            single_quoted = True
        elif char == "#" and (index == 0 or raw[index - 1].isspace()):
            return raw[:index].rstrip()
        index += 1
    if single_quoted or double_quoted:
        raise StateYamlError(f"line {line_number}: unterminated quoted scalar")
    return raw.rstrip()


def split_mapping_entry(content: str, line_number: int) -> tuple[str, str]:
    single_quoted = False
    double_quoted = False
    escaped = False
    index = 0
    while index < len(content):
        char = content[index]
        if double_quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                double_quoted = False
            index += 1
            continue
        if single_quoted:
            if char == "'":
                if index + 1 < len(content) and content[index + 1] == "'":
                    index += 2
                    continue
                single_quoted = False
            index += 1
            continue
        if char == '"':
            double_quoted = True
        elif char == "'":
            single_quoted = True
        elif char == ":" and (
            index + 1 == len(content) or content[index + 1].isspace()
        ):
            key = content[:index].strip()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", key):
                raise StateYamlError(
                    f"line {line_number}: unsupported or invalid mapping key"
                )
            return key, content[index + 1 :].strip()
        index += 1
    raise StateYamlError(f"line {line_number}: expected a mapping entry")


def parse_yaml_scalar(raw: str, line_number: int) -> Any:
    if raw in {"null", "Null", "NULL", "~"}:
        return None
    if raw in {"true", "True", "TRUE"}:
        return True
    if raw in {"false", "False", "FALSE"}:
        return False
    if raw.startswith('"'):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StateYamlError(
                f"line {line_number}: invalid double-quoted scalar: {exc.msg}"
            ) from exc
        if not isinstance(value, str):
            raise StateYamlError(f"line {line_number}: expected a quoted string")
        return value
    if raw.startswith("'"):
        if len(raw) < 2 or not raw.endswith("'"):
            raise StateYamlError(f"line {line_number}: unterminated single-quoted scalar")
        inner = raw[1:-1]
        index = 0
        output: list[str] = []
        while index < len(inner):
            if inner[index] != "'":
                output.append(inner[index])
                index += 1
                continue
            if index + 1 >= len(inner) or inner[index + 1] != "'":
                raise StateYamlError(
                    f"line {line_number}: single quote must be escaped as two quotes"
                )
            output.append("'")
            index += 2
        return "".join(output)
    if raw.startswith(("[", "{")):
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StateYamlError(
                f"line {line_number}: invalid flow collection: {exc.msg}"
            ) from exc
    if raw.startswith(("&", "*", "!", "|", ">")):
        raise StateYamlError(
            f"line {line_number}: unsupported YAML feature in strict state profile"
        )
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)", raw):
        return int(raw)
    return raw


YamlLine = tuple[int, int, str]


def tokenize_state_yaml(text: str) -> list[YamlLine]:
    lines: list[YamlLine] = []
    for line_number, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw:
            raise StateYamlError(f"line {line_number}: tabs are not allowed")
        content = strip_yaml_comment(raw, line_number)
        if not content.strip():
            continue
        indent = len(content) - len(content.lstrip(" "))
        if indent % 2:
            raise StateYamlError(
                f"line {line_number}: indentation must use two-space steps"
            )
        lines.append((line_number, indent, content[indent:]))
    if not lines:
        raise StateYamlError("document is empty")
    if lines[0][1] != 0:
        raise StateYamlError(f"line {lines[0][0]}: root must start at indentation zero")
    return lines


def parse_mapping(
    lines: list[YamlLine], index: int, indent: int
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while index < len(lines):
        line_number, line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise StateYamlError(f"line {line_number}: unexpected indentation")
        if content == "-" or content.startswith("- "):
            break
        key, raw_value = split_mapping_entry(content, line_number)
        if key in result:
            raise StateYamlError(f"line {line_number}: duplicate key {key!r}")
        index += 1
        if raw_value:
            result[key] = parse_yaml_scalar(raw_value, line_number)
        elif index < len(lines) and lines[index][1] > indent:
            if lines[index][1] != indent + 2:
                raise StateYamlError(
                    f"line {lines[index][0]}: nested block must indent by two spaces"
                )
            result[key], index = parse_yaml_block(lines, index, indent + 2)
        else:
            result[key] = None
    return result, index


def parse_sequence(
    lines: list[YamlLine], index: int, indent: int
) -> tuple[list[Any], int]:
    result: list[Any] = []
    while index < len(lines):
        line_number, line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise StateYamlError(f"line {line_number}: unexpected indentation")
        if content != "-" and not content.startswith("- "):
            break
        tail = content[1:].strip()
        index += 1
        if not tail:
            if index >= len(lines) or lines[index][1] <= indent:
                result.append(None)
                continue
            if lines[index][1] != indent + 2:
                raise StateYamlError(
                    f"line {lines[index][0]}: sequence item must indent by two spaces"
                )
            item, index = parse_yaml_block(lines, index, indent + 2)
            result.append(item)
            continue
        try:
            key, raw_value = split_mapping_entry(tail, line_number)
        except StateYamlError:
            result.append(parse_yaml_scalar(tail, line_number))
            if index < len(lines) and lines[index][1] > indent:
                raise StateYamlError(
                    f"line {lines[index][0]}: scalar sequence item has nested content"
                )
            continue
        item_map: dict[str, Any] = {}
        if raw_value:
            item_map[key] = parse_yaml_scalar(raw_value, line_number)
        elif index < len(lines) and lines[index][1] > indent + 2:
            if lines[index][1] != indent + 4:
                raise StateYamlError(
                    f"line {lines[index][0]}: nested block must indent by two spaces"
                )
            item_map[key], index = parse_yaml_block(lines, index, indent + 4)
        else:
            item_map[key] = None
        if index < len(lines) and lines[index][1] == indent + 2:
            extra, index = parse_mapping(lines, index, indent + 2)
            duplicate = set(item_map).intersection(extra)
            if duplicate:
                raise StateYamlError(
                    f"line {line_number}: duplicate key {sorted(duplicate)[0]!r}"
                )
            item_map.update(extra)
        result.append(item_map)
    return result, index


def parse_yaml_block(
    lines: list[YamlLine], index: int, indent: int
) -> tuple[Any, int]:
    if index >= len(lines) or lines[index][1] != indent:
        line_number = lines[index][0] if index < len(lines) else "EOF"
        raise StateYamlError(f"line {line_number}: missing block at indentation {indent}")
    content = lines[index][2]
    if content == "-" or content.startswith("- "):
        return parse_sequence(lines, index, indent)
    return parse_mapping(lines, index, indent)


def parse_state_yaml(text: str) -> dict[str, Any]:
    lines = tokenize_state_yaml(text)
    value, index = parse_yaml_block(lines, 0, 0)
    if index != len(lines):
        raise StateYamlError(f"line {lines[index][0]}: unexpected trailing content")
    if not isinstance(value, dict):
        raise StateYamlError("root must be a mapping")
    return value


def load_state(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        text = path.read_text(encoding="utf-8")
        return parse_state_yaml(text)
    except (OSError, StateYamlError) as exc:
        errors.append(f"{path}: invalid YAML ({STATE_PARSER_PROFILE}): {exc}")
        return None


def validate_state_document(
    state: dict[str, Any],
    mode: str,
    contract: dict[str, Any],
    errors: list[str],
) -> None:
    contract_binding = state.get("contract")
    if isinstance(contract_binding, dict):
        contract_binding = contract_binding.get("id")
    if contract_binding != contract["contract_id"]:
        errors.append("state.yaml does not bind to the compiler contract")

    goal_state = state.get("goal")
    nested_mode = (
        goal_state.get("generation_mode") if isinstance(goal_state, dict) else None
    )
    top_level_mode = state.get("generation_mode")
    declared_modes = [
        value for value in (nested_mode, top_level_mode) if value is not None
    ]
    if not declared_modes or any(value != mode for value in declared_modes):
        errors.append(f"state.yaml does not declare generation_mode: {mode}")

    nested_complete = (
        goal_state.get("full_outcome_complete")
        if isinstance(goal_state, dict)
        else None
    )
    top_level_complete = state.get("full_outcome_complete")
    completion_values = [
        value
        for value in (nested_complete, top_level_complete)
        if value is not None
    ]
    if not completion_values:
        errors.append("state.yaml lacks full_outcome_complete")
    elif not all(isinstance(value, bool) for value in completion_values):
        errors.append("state.yaml full_outcome_complete must be boolean")

    tasks = state.get("tasks")
    if not isinstance(tasks, list):
        errors.append("state.yaml tasks must be a list")
        tasks = []
    malformed_tasks = [
        index
        for index, task in enumerate(tasks, start=1)
        if not isinstance(task, dict)
    ]
    for index in malformed_tasks:
        errors.append(f"state.yaml task {index} must be a mapping")
    active_count = sum(
        1
        for task in tasks
        if isinstance(task, dict) and task.get("status") == "active"
    )
    expected_active = contract["state_invariants"]["active_task_count"]
    if active_count != expected_active:
        errors.append(f"state.yaml must contain exactly {expected_active} active task")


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
        worker_prompt = operative_markdown(worker_prompt)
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
    for field in ("owner_outcome_mapping", "verification_evidence", "unresolved_risks"):
        value = completion.get(field)
        if not isinstance(value, list):
            errors.append(f"completion receipt {field} must be a list")
    owner_mapping = completion.get("owner_outcome_mapping")
    if isinstance(owner_mapping, list) and not owner_mapping:
        errors.append("completion receipt lacks owner outcome mapping")
    evidence = completion.get("verification_evidence")
    if isinstance(evidence, list) and not evidence:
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
        goal_text = operative_markdown(goal_path.read_text(encoding="utf-8"))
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
        placeholders = unresolved_placeholders(goal_text)
        if placeholders:
            errors.append(
                "goal.md contains unresolved placeholders: " + ", ".join(placeholders)
            )

    if mode in {"standard", "full"}:
        state_path = root / "state.yaml"
        if state_path.is_file():
            state = load_state(state_path, errors)
            if state is not None:
                validate_state_document(state, mode, contract, errors)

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
        "state_parser": STATE_PARSER_PROFILE,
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

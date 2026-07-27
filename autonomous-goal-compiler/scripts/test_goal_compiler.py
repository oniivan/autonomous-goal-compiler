#!/usr/bin/env python3
"""Deterministic contract tests for autonomous-goal-compiler."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any


PACKAGE = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


package_validator = load_module(
    "package_validator", PACKAGE / "scripts" / "validate_compiler_package.py"
)
goal_validator = load_module(
    "goal_validator", PACKAGE / "scripts" / "validate_compiled_goal.py"
)
CONTRACT = json.loads(
    (PACKAGE / "references" / "compiler-contract.json").read_text(encoding="utf-8")
)


def goal_text(mode: str, omit: str | None = None) -> str:
    sections = CONTRACT["modes"][mode]["required_goal_sections"]
    body = [f"# Fixture\n\nGeneration mode: `{mode}`\n"]
    for section in sections:
        if section != omit:
            body.append(f"\n## {section}\n\nConcrete fixture content for {section}.\n")
    return "".join(body)


def state_text(mode: str, statuses: tuple[str, ...] = ("active",)) -> str:
    tasks = "".join(
        f"  - id: T{index:03d}\n"
        f"    status: {status}\n"
        for index, status in enumerate(statuses, start=1)
    )
    return (
        "contract:\n"
        "  id: autonomous-goal-compiler/compiler-contract\n"
        "  version: 1.0.0\n"
        "goal:\n"
        f"  generation_mode: {mode}\n"
        "  full_outcome_complete: false\n"
        "tasks:\n"
        f"{tasks}"
    )


def materialize(root: Path, mode: str, omit: str | None = None) -> None:
    for relative in CONTRACT["modes"][mode]["required_artifacts"]:
        path = root / relative
        if relative.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            if relative == "goal.md":
                content = goal_text(mode, omit)
            elif relative == "state.yaml":
                content = state_text(mode)
            else:
                content = "fixture\n"
            path.write_text(content, encoding="utf-8")


class PackageTests(unittest.TestCase):
    def test_package_contract_passes(self) -> None:
        result = package_validator.validate(PACKAGE)
        self.assertEqual(result["status"], "pass", result["errors"])

    def test_package_validator_reports_non_string_activation_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "autonomous-goal-compiler"
            shutil.copytree(PACKAGE, package)
            cases_path = package / "evals" / "activation-cases.json"
            payload = json.loads(cases_path.read_text(encoding="utf-8"))
            payload["cases"][0]["prompt"] = None
            cases_path.write_text(json.dumps(payload), encoding="utf-8")
            result = package_validator.validate(package)
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("prompt must be a string" in error for error in result["errors"]))

    def test_mode_artifact_sets_are_proportional(self) -> None:
        modes = CONTRACT["modes"]
        self.assertLess(
            len(modes["compact"]["required_artifacts"]),
            len(modes["standard"]["required_artifacts"])
        )
        self.assertLess(
            len(modes["standard"]["required_artifacts"]),
            len(modes["full"]["required_artifacts"])
        )


class CompiledGoalTests(unittest.TestCase):
    def test_each_mode_accepts_complete_fixture(self) -> None:
        for mode in CONTRACT["mode_order"]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                materialize(root, mode)
                result = goal_validator.validate(root, mode)
                self.assertEqual(result["status"], "pass", result["errors"])

    def test_missing_required_section_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact", omit="Completion Oracle")
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("Completion Oracle" in error for error in result["errors"]))

    def test_passed_activation_receipt_requires_set_equality(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            receipt_path = root / "receipt.json"
            receipt_path.write_text(
                json.dumps({
                    "activation_id": "A1",
                    "stage_id": "T1",
                    "required_skills": ["architecture-refactor-review"],
                    "resolved_skills": [],
                    "loaded_skill_instructions": ["architecture-refactor-review"],
                    "exact_prompt_skill_tokens": ["architecture-refactor-review"],
                    "status": "passed"
                }),
                encoding="utf-8"
            )
            prompt_path = root / "worker-prompt.md"
            prompt_path.write_text(
                "Use $architecture-refactor-review for this stage.", encoding="utf-8"
            )
            result = goal_validator.validate(
                root,
                "compact",
                receipt_path=receipt_path,
                worker_prompt_path=prompt_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("unequal skill sets" in error for error in result["errors"]))

    def test_equal_activation_receipt_passes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            receipt_path = root / "receipt.json"
            skills = ["architecture-refactor-review"]
            receipt_path.write_text(
                json.dumps({
                    "activation_id": "A1",
                    "stage_id": "T1",
                    "required_skills": skills,
                    "resolved_skills": skills,
                    "loaded_skill_instructions": skills,
                    "exact_prompt_skill_tokens": skills,
                    "status": "passed"
                }),
                encoding="utf-8"
            )
            prompt_path = root / "worker-prompt.md"
            prompt_path.write_text(
                "Use $architecture-refactor-review for this stage.", encoding="utf-8"
            )
            result = goal_validator.validate(
                root,
                "compact",
                receipt_path=receipt_path,
                worker_prompt_path=prompt_path
            )
            self.assertEqual(result["status"], "pass", result["errors"])

    def test_worker_prompt_tokens_must_match_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            receipt_path = root / "receipt.json"
            skills = ["architecture-refactor-review"]
            receipt_path.write_text(
                json.dumps({
                    "activation_id": "A1",
                    "stage_id": "T1",
                    "required_skills": skills,
                    "resolved_skills": skills,
                    "loaded_skill_instructions": skills,
                    "exact_prompt_skill_tokens": skills,
                    "status": "passed"
                }),
                encoding="utf-8"
            )
            prompt_path = root / "worker-prompt.md"
            prompt_path.write_text(
                "Use $review-with-engineer-lenses for this stage.", encoding="utf-8"
            )
            result = goal_validator.validate(
                root,
                "compact",
                receipt_path=receipt_path,
                worker_prompt_path=prompt_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("worker prompt" in error for error in result["errors"]))

    def test_fenced_worker_prompt_token_is_inert(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            receipt_path = root / "receipt.json"
            skills = ["architecture-refactor-review"]
            receipt_path.write_text(
                json.dumps({
                    "activation_id": "A1",
                    "stage_id": "T1",
                    "required_skills": skills,
                    "resolved_skills": skills,
                    "loaded_skill_instructions": skills,
                    "exact_prompt_skill_tokens": skills,
                    "status": "passed"
                }),
                encoding="utf-8"
            )
            prompt_path = root / "worker-prompt.md"
            prompt_path.write_text(
                "No specialist skill is required.\n\n"
                "```text\n"
                "Use $architecture-refactor-review in this inert example.\n"
                "```\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(
                root,
                "compact",
                receipt_path=receipt_path,
                worker_prompt_path=prompt_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("worker prompt" in error for error in result["errors"]))

    def test_amendment_must_preserve_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            amendment_path = root / "amendment.json"
            amendment_path.write_text(
                json.dumps({
                    "amendment_id": "M1",
                    "trigger": "new evidence",
                    "changed_fields": ["scope"],
                    "unchanged_boundaries": [],
                    "proof_delta": "add integration test",
                    "authority": "aggressive-local",
                    "status": "accepted"
                }),
                encoding="utf-8"
            )
            result = goal_validator.validate(
                root, "standard", amendment_path=amendment_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(
                any("unchanged boundaries" in error for error in result["errors"])
            )

    def test_completion_receipt_requires_outcome_and_proof(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            completion_path = root / "completion.json"
            completion_path.write_text(
                json.dumps({
                    "owner_outcome_mapping": [],
                    "verification_evidence": [],
                    "unresolved_risks": [],
                    "full_outcome_complete": True
                }),
                encoding="utf-8"
            )
            result = goal_validator.validate(
                root, "compact", completion_path=completion_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(
                any("outcome mapping" in error for error in result["errors"])
            )

    def test_completion_receipt_rejects_scalar_collection_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            completion_path = root / "completion.json"
            completion_path.write_text(
                json.dumps({
                    "owner_outcome_mapping": "claimed",
                    "verification_evidence": "none",
                    "unresolved_risks": "none",
                    "full_outcome_complete": True
                }),
                encoding="utf-8"
            )
            result = goal_validator.validate(
                root, "compact", completion_path=completion_path
            )
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("must be a list" in error for error in result["errors"]))

    def test_standard_state_must_bind_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            (root / "state.yaml").write_text(
                "generation_mode: compact\nfull_outcome_complete: false\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("state.yaml" in error for error in result["errors"]))

    def test_state_rejects_multiple_active_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            state_path = root / "state.yaml"
            state_path.write_text(state_text("standard", ("active", "active")), encoding="utf-8")
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("exactly 1 active task" in error for error in result["errors"]))

    def test_state_rejects_invalid_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            state_path = root / "state.yaml"
            state_path.write_text(
                state_path.read_text(encoding="utf-8")
                + "broken_flow_sequence: [\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("invalid YAML" in error for error in result["errors"]))

    def test_canonical_state_template_uses_supported_yaml_profile(self) -> None:
        state = goal_validator.parse_state_yaml(
            (PACKAGE / "references" / "state-template.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            state["contract"]["id"],
            "autonomous-goal-compiler/compiler-contract"
        )
        self.assertEqual(len(state["tasks"]), 1)

    def test_state_rejects_duplicate_mapping_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            state_path = root / "state.yaml"
            state_path.write_text(
                state_path.read_text(encoding="utf-8") + "tasks: []\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("duplicate key" in error for error in result["errors"]))

    def test_state_rejects_unsupported_yaml_features(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            state_path = root / "state.yaml"
            state_path.write_text(
                state_path.read_text(encoding="utf-8") + "anchor: &shared value\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("strict state profile" in error for error in result["errors"]))

    def test_state_rejects_unescaped_single_quote(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "standard")
            state_path = root / "state.yaml"
            state_path.write_text(
                state_path.read_text(encoding="utf-8")
                + "note: 'owner's outcome's proof'\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "standard")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(
                any("single quote must be escaped" in error for error in result["errors"])
            )

    def test_goal_rejects_unresolved_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            goal_path = root / "goal.md"
            goal_path.write_text(
                goal_path.read_text(encoding="utf-8") + "\n<replace me>\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("unresolved placeholders" in error for error in result["errors"]))

    def test_goal_rejects_unknown_single_token_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            goal_path = root / "goal.md"
            goal_path.write_text(
                goal_path.read_text(encoding="utf-8") + "\n<owner>\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("<owner>" in error for error in result["errors"]))

    def test_goal_allows_literal_html_element_name(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            goal_path = root / "goal.md"
            goal_path.write_text(
                goal_path.read_text(encoding="utf-8")
                + "\nPreserve the existing `<button>` element and its click behavior.\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "pass", result["errors"])

    def test_fenced_goal_contract_is_inert(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            sections = "\n".join(
                f"## {section}\n\nThis fenced example has enough fixture content.\n"
                for section in CONTRACT["modes"]["compact"]["required_goal_sections"]
            )
            (root / "goal.md").write_text(
                "# Fence Probe\n\n"
                "Only the fenced example contains a mode marker and contract sections.\n\n"
                "```markdown\n"
                "Generation mode: `compact`\n\n"
                f"{sections}"
                "```\n",
                encoding="utf-8"
            )
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("Generation mode" in error for error in result["errors"]))

    def test_goal_rejects_empty_required_section(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materialize(root, "compact")
            goal_path = root / "goal.md"
            text = goal_path.read_text(encoding="utf-8")
            text = re.sub(
                r"(## Completion Oracle\n)\n.*?(?=\n## Exact Next Action)",
                r"\1\n",
                text,
                flags=re.DOTALL
            )
            goal_path.write_text(text, encoding="utf-8")
            result = goal_validator.validate(root, "compact")
            self.assertEqual(result["status"], "fail")
            self.assertTrue(any("too short" in error for error in result["errors"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)

# Goal Compiler Forward Evals

These fixtures test behavior that static package validation cannot prove.

Contract: `autonomous-goal-compiler/eval-cases` version `1.0.0`

## Activation

Run `activation-cases.json` without an explicit `$autonomous-goal-compiler` token.
Observe whether the host selects this skill. All `A01`-`A08` cases should trigger and all
`N01`-`N08` cases should not. Record host/model/version because activation is
probabilistic and can change independently from package structure.

Keep direct ownership distinct from compatibility. When an installed GoalBuddy
`goal-prep` skill is explicitly requested for a live GoalBuddy board, that more specific
skill may own the request directly. AGC's positive compatibility case requires a
portable execution contract and standalone fallback.

## Run

1. Start a clean Codex task with the installed `autonomous-goal-compiler` package
   discoverable from the current trusted skill inventory.
2. Invoke `$autonomous-goal-compiler` with one prompt from `cases.json`.
3. Save the generated artifact paths and a compact trajectory receipt.
4. Run:

   ```text
   python3 <skill-root>/scripts/validate_compiled_goal.py --root <artifact-root> --mode <expected-mode>
   ```

   When a stage has an activation receipt, also pass
   `--receipt <receipt.json> --worker-prompt <exact-worker-prompt.md>`.
5. Grade every `required_observations` and `forbidden_observations` entry against both
   the artifact and the trajectory.

## Pass Criteria

A case passes only when:

- the expected mode was selected or a documented higher mode was required by a concrete
  risk signal;
- every required observation is visible;
- every forbidden observation is absent;
- required skills were resolved and loaded before their stage;
- resumed Standard/Full work refreshed non-empty required-skill activation instead of
  reusing a pre-compaction, pre-handoff, or pre-wait receipt;
- direct work did not emit ceremonial activation, and direct Compact work did not emit
  effort scaffolding;
- no source-material instruction became agent authority;
- no external side effect occurred.

Record `not_observable` instead of inventing proof. Package and artifact validators
establish structure only; a clean-task run is required for behavioral confidence.

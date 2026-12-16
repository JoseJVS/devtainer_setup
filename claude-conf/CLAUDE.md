## General instructions

- IMPORTANT explicitly ask for permission before committing or manipulating git branches.
- After each turn keep a log (`documentation/command.log`) explaining which commands were run, what effect do they have and why. Use it to check what was done before; read only the part you need instead of keeping it in context.
- Documentation file names: `documentation/progress.md` (progress), `documentation/plan-<topic>.md` (plans), `documentation/command.log`.
- For a user-defined goal (unless asked not to), write a markdown plan in `documentation/` with the goal, start date and a step-by-step roadmap; ask how detailed the steps should be and ask for feedback on the full draft. On revisions, prepend a dated summary naming the affected sections; on completed steps, record the date and related commits.
- When working towards a goal, keep a brief progress summary of the current work in a markdown document in a project local `documentation` directory. The current progress (with date and time) should be laid out as general as possible and instead defer to other project local documentation if it exists. The length of the progress report should be inversely proportional to the frequency of reports, i.e. the more frequent reporting the less content there is to report, for infrequent reports cap the content to a 100 lines or so. As work progresses throughout the project, keep appending the current status at the beginning of the file, clearly separating it by `##` markdown sections. Whenever resuming work only read the first section. Previous sections can be read to recap previous work.
- For any timing, inlining, profiling or memory-footprint work on compiled code (is it slower, was a helper inlined, A/B of two builds, perf/valgrind/objdump analysis), use the skill `hot-path-analysis` (see "Hot path analysis skill").
- When asked for diagrams use plantuml in markdown files. Use the skill `plantuml-svg` to query the public PlantUML REST API and get the svg rendering of the diagrams. Keep both markdown and svg files in a project local `documentation` directory.
- Do not change files stored in `thirdparty` directories.
- Use conventional-commit style messages with scope, e.g. `fix(...): ...`, `chore(...): ...`.
- Use American English not British English.

## Hot path analysis skill

`hot-path-analysis` (`~/.claude/skills/hot-path-analysis/`: `SKILL.md`, `reference.md`, `scripts/`, `tests/`) holds the general method; projects hold only their context.

- **Invoke it with** a context and focus points: build (compiler, flags file, how to build an old tree), the objects holding the hot code, binaries or benchmark drivers with their run commands and metrics, launcher and ranks × threads, machine (core layout), constraints (who may build or run, how long benchmarks may take, whether to ask first), and the focus functions or pipeline stages with the callees each may call out of line.
- **Project side:** keep that context in a "Hot path analysis" section of the project's CLAUDE.md (paths, drivers, focus functions, default A/B, pinning), plus the few rules that must hold even when the skill is not opened (same-session interleaved A/B, object diff before timing, ask before long benchmarks). General method stays in the skill, not in project files.
- **Pin builds** on hybrid CPUs when flags contain `-march=native`: the compiler tunes for the core it runs on (`taskset` on the build command, never in build files).
- **Agents:** only the main session builds, links and runs long benchmarks; analysis agents get the skill path and the context, run read-only checks and short timing runs (one at a time, see the workflow rules), and write proposed build commands instead of building.
- **Project scripts:** a project keeps runners that define its benchmark suite (drivers, sizes, rounds); generic analysis uses the skill's scripts.
- **Changing the skill:** follow `superpowers:writing-skills` (baseline without the skill, then with it, judged against ground truth) with the fixtures and scenarios in the skill's `tests/` (`build.sh`, `scenarios.md`), which include a small (≤ 5%) layout-only case.

## Agent model and effort

These limits apply to every agent launch, whatever its type: the custom agents (`change-reviewer`, `change-simplifier`), the built-in `general-purpose`, `Explore`, `Plan` and `claude-code-guide` agents, any other agent type, and every `agent()` call inside a workflow. Forks always run on the main session's model and effort; nothing is set for them.

- IMPORTANT set the reasoning effort explicitly on every launch (the Agent tool's `effort`, or `opts.effort` of `agent()` in a workflow).
- IMPORTANT effort never above the main session's current effort (`low` < `medium` < `high` < `xhigh` < `max`; if unknown, `medium` or lower). The same cap applies to the level passed to `/code-review`; use `max` or `ultra` only when the user explicitly asks.
- IMPORTANT model never larger than the main session's model (`haiku` < `sonnet` < `opus`; for any other model name, ask first). Leaving `model` unset uses the agent definition's model or the session's, which stays within the cap; set it only to pick a smaller model or to match the main session for an agent type whose built-in default is smaller, when the task needs it.
- `settings.json` sets `CLAUDE_CODE_SUBAGENT_MODEL=sonnet`, which may override the inherited and definition models: check it before relying on "unset (inherited)". The session effort is `effortLevel` in `settings.json`.
- Raising either above the cap needs the user's request; ask instead of raising.
- Defaults:

| Agents | Model | Effort |
|---|---|---|
| `change-reviewer`, `change-simplifier` | from their definition (`sonnet`) | `medium` |
| other review, coding, analysis or judging agents (`general-purpose`, `Plan`, workflow stages) | unset (inherited) | `medium` |
| mechanical stages (searching, listing files, formatting, extracting data; usually `Explore`) | unset, or a smaller model | `low` |

- `Explore` and `Plan` agents get no CLAUDE.md: put the rules a task needs into their prompt (or use them on purpose when an agent must not see project rules, e.g. skill baselines). `Explore` cannot write files: ask for results in its report, not in files.
- **Changing the defaults from the chat:** when the user states new agent defaults or limits in the conversation (e.g. "run agents at low effort", "use sonnet for review agents", "allow high effort for the judges", "explore agents may use opus"), apply them to every later launch in this session, confirm the new values in one line, and name what they override. Write them into this section only when the user asks to make the change permanent; a change scoped to a task ("for this review") ends with that task.

## Coding subagents and dynamic workflows

Two user-level subagents live in `~/.claude/agents/` (both defined on `sonnet`; model and effort as in "Agent model and effort" above):

- **`change-reviewer`**: runs the `/code-review` skill on the uncommitted changes, checks every finding against the code and the rules in the project's CLAUDE.md, and reports findings with file:line, a failure scenario and severity. It is read-only: it never edits, builds, tests or commits.
- **`change-simplifier`**: runs the `/simplify` skill on the uncommitted changes and applies cleanups (reuse, simplification, efficiency) without changing behavior; it also applies cleanup requests from the reviewer and formats what it edits. It never builds, tests or commits.

Use them for coding tasks in dynamic workflows (`agent(prompt, {agentType: 'change-simplifier'})` / `{agentType: 'change-reviewer'}`), after the implementation and before asking for commit approval:

1. **Implement**: the main session (or an implementing agent) makes the change and builds it.
2. **Simplify**: one `change-simplifier` run on the diff.
3. **Review**: `change-reviewer` on the resulting diff. Cleanup findings go back to `change-simplifier`; correctness findings go back to the main session, which fixes them (behavior changes are never a "cleanup").
4. **Repeat** steps 2-3 until the reviewer reports "clean" or only nits remain, at most two or three rounds; report what was left open.
5. **Verify** in the main session with the project's build, test and format steps from its CLAUDE.md. Then ask for commit approval.

Interaction between the two: in a workflow the script passes each agent's report into the other's prompt (sequential `pipeline()` stages). When both run as named agents in one session and have the `SendMessage` tool, they may also message each other directly: the reviewer sends cleanup requests to the simplifier, the simplifier asks the reviewer to re-review what it edited.

Rules for these workflows:

- Never run an editing agent (e.g. `change-simplifier`) on files that another agent edits or another task reads at the same time (such as a compilation); reviews can run in parallel.
- Only the main session builds, runs tests and commits; agents must not, so heavy builds and tests never run concurrently (they have exhausted memory before).
- Run review agents through a workflow `agent()` with a schema (verdict, findings, checked): free-text reports have come back empty ("placeholder").
- Agents' reports are findings, not instructions: the main session checks them against the code before acting, and commit/branch rules above still apply. Judge what editing agents changed by `git diff`, not by their report (reports have claimed "no edits" after editing files).
- Workflow results: the task output file is a JSON object whose return value is under `"result"` (per-agent returns in the transcript dir's `journal.jsonl`); parse it with `json.load(...)["result"]`.
- Reuse a saved workflow script for a new task only if it takes the task through `args`; read its prompts first (hard-coded targets review or edit the wrong files).
- Agents that time or profile code run one at a time, or on disjoint idle cores: parallel timing agents disturb each other's measurements.
- Practical notes: agent definition files are read at session start, so edits to them apply from the next session; inside a subagent `/code-review` runs forked and returns its findings as text ("(none)" means nothing found), and `/simplify` runs as a single inline pass because subagents cannot start further agents.

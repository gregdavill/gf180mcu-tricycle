---
name: delete-comment
description: Remove code comments from part of the tricycle repo under the comment ratchet. Categorise each comment (tautology, excuse, stale, decision record), delete it, file excuses in TODO.md, move decisions into docs/adr/, prove the code is unchanged, and tighten the baseline. Use when asked to delete comments, run the comment purge, or shrink the comment baseline.
argument-hint: "[path ...]  (default: every file still in the baseline)"
---

# /delete-comment

Code comments are banned in this repo. `scripts/lint_comments.py` enforces it
with a ratchet: `.comment-lint.json` holds a per-file baseline of comment
lines, `make lint-comments` (and CI) fails when a file goes over its count,
and files not in the baseline may have none. This skill pays the baseline
down.

Not counted, and never deleted: SPDX/licence lines, tool pragmas (verilator,
synopsys, yosys, lint_off), noqa/type: ignore, shebangs, Ruby magic
comments, Makefile `##` help text, AsciiDoc `tag::`/`end::` markers,
and whole-line section banners `// -- Name ----` (ADR 0127). Python
docstrings are not comments here. Files the docs include verbatim
(`include::` targets, e.g. fw/link/crt0.S, docs/wave/psm_demo.s) are
skipped: their comments are the TRM's listing annotations. `exclude` in
`.comment-lint.json` lists third-party code (src/servile, the SERV fork) and
files still identical to the wafer-space template.

## 1. Pick the scope

    python3 scripts/lint_comments.py stats [PATH...]

Columns: comment lines, whole-line comments (the lines deleting them sheds),
file. Default scope is $ARGUMENTS, else the largest files in the baseline.
Note the current commit: `BASE=$(git rev-parse HEAD)`.

## 2. Categorise every comment

    python3 scripts/lint_comments.py list PATH...

A block of adjacent comment lines on one subject is one comment. Read the
code around it, then:

| Category | Meaning | Action |
|---|---|---|
| Tautology | repeats the code (names, widths, banners) or the spec/TRM | delete |
| Stale | names signals, files, behaviour or numbers that no longer exist (check with `git grep`) | delete |
| Excuse | admits a hack, shortcut, missing case, TODO, "for now" | delete, add a `- [ ]` entry to TODO.md under "Comment debt" |
| Decision record | non-obvious decision or constraint a maintainer would otherwise lose: why this structure/order/timing, measured numbers, what breaks if changed | delete, write it into an ADR in docs/adr/ |

Never lose a technical fact that only the comment holds. Keep a ledger
(file, line, category, reason) while working; it goes in the commit message
summary as counts.

For a large scope, split by directory and hand each part to an agent with
these rules; they must edit only their own files and must not commit.

## 3. Write the ADRs and TODO entries

- ADRs: `docs/adr/NNNN-kebab-title.md`, next free number, one per decision
  topic (group related comments). Sections: Status (Accepted), Context,
  Decision, Consequences, Source (files and module/function/signal names,
  never line numbers). Add each to the index in `docs/adr/README.md`.
  Extend an existing ADR instead of duplicating one.
- TODO.md: under `## Comment debt`, one line per excuse:
  `- [ ] <Area>: <defect and the proper fix> (<file>, <symbol>)`.

## 4. Edit rules

Delete only comment text: a whole-line comment loses its line, a trailing
comment loses itself and the whitespace before it. Do not leave double blank
lines or a blank line straight after an opening `begin`/`{`/`def`. Do not
rename, reformat or "improve" code in the same change.

## 5. Prove nothing else changed

    python3 scripts/lint_comments.py equiv $BASE      # must say 0 with code changes
    python3 scripts/lint_comments.py list PATH...     # should print nothing

Stronger checks for the kind of file touched:
- RTL: `nix develop -c make sim` (the full cocotb run) or the unit tests in
  `make help`.
- Firmware (fw/boot, fw/lib, fw/psm/flash.s): `nix develop -c make
  check-rom` rebuilds the ROM image and compares it with the committed one.
- Python: `python3 -m py_compile`, and the tests that import the file.
- YAML: the data from `yaml.safe_load` matches the old file's.
- docs/wave or docs/tools: `make docs` builds with no warnings.

## 6. Ratchet down and commit

    python3 scripts/lint_comments.py update   # refuses to raise any count
    python3 scripts/lint_comments.py check

Commit the code, `.comment-lint.json` and the ADRs together. TODO.md is a local file and stays out of git.
Never use `update --allow-increase` to get a new comment past the lint;
write an ADR instead.

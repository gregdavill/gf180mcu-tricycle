#!/usr/bin/env python3
"""Comment ratchet: code comments are banned outside the baseline.

  check            fail if a file has more comment lines than its baseline
                   entry (files not in the baseline are allowed none)
  update           rewrite the baseline from the tree; refuses increases
                   unless --allow-increase
  list [PATH...]   print every counted comment, file:line
  stats [PATH...]  comment lines per file, and the lines deleting them sheds
  equiv REV [PATH...]
                   check that files changed since REV differ from REV only
                   in comments and blank lines

Decisions go in docs/adr/, known defects in TODO.md.
"""

import argparse
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, ".comment-lint.json")

C_EXT = {".sv", ".svh", ".v", ".vh", ".c", ".h", ".ld", ".js",
         ".rdl"}
HASH_EXT = {".mk", ".tcl", ".sdc", ".yaml", ".yml", ".nix", ".sh", ".cfg",
            ".toml", ".rb"}
PREPROC = re.compile(r"#\s*(include|define|undef|if|ifdef|ifndef|elif|else|"
                     r"endif|error|warning|pragma|line)\b")
ALLOWED = re.compile(
    r"^(//|/\*|#|;)\s*(verilator|synopsys|synthesis|yosys|pragma|spyglass|"
    r"lint_o(n|ff)|noqa|type:\s*ignore|fmt:\s*o(n|ff)|pylint:|shellcheck|"
    r"frozen_string_literal|-\*-|eslint|(tag|end)::)\b|"
    r"SPDX-|Copyright")


SECTION = re.compile(r"^// -- [A-Z][^-]*[^ -] -{4,}$")


LICENCE = re.compile(r"Licensed under|WITHOUT WARRANTIES|Permission is hereby "
                     r"granted")


def lang_of(path, text):
    base = os.path.basename(path)
    ext = os.path.splitext(path)[1]
    if base == "Makefile" or ext == ".mk":
        return "make"
    if ext == ".py":
        return "py"
    if ext == ".S":
        return "S"
    if ext == ".s":
        return "psm"
    if ext in C_EXT:
        return "c"
    if ext in HASH_EXT:
        return "hash"
    first = text.split("\n", 1)[0]
    if first.startswith("#!"):
        if "node" in first:
            return "c"
        if "python" in first:
            return "py"
        return "hash"
    return None


def scan(text, lang):
    """Return (comments, code): comments as (line, text) per physical line,
    code as the text with every comment removed."""
    if lang == "py":
        return scan_py(text)
    out, comments = [], []
    lines = text.split("\n")
    in_block = False
    for n, line in enumerate(lines, 1):
        code, i, quote = [], 0, None
        if n == 1 and line.startswith("#!"):
            out.append(line)
            continue
        directive = lang == "S" and PREPROC.match(line.lstrip())
        while i < len(line):
            ch = line[i]
            if in_block:
                end = line.find("*/", i)
                stop = len(line) if end < 0 else end + 2
                comments.append((n, line[i:stop]))
                in_block = end < 0
                i = stop
                continue
            if quote:
                code.append(ch)
                if ch == "\\" and lang != "hash" and i + 1 < len(line):
                    code.append(line[i + 1])
                    i += 1
                elif ch == quote:
                    quote = None
                i += 1
                continue
            prev = line[i - 1] if i else " "
            if lang in ("c", "S"):
                if ch == '"':
                    quote = ch
                elif line.startswith("//", i):
                    comments.append((n, line[i:]))
                    break
                elif line.startswith("/*", i):
                    in_block = True
                    i += 2
                    comments.append((n, "/*"))
                    continue
                elif lang == "S" and ch == "#" and not directive:
                    comments.append((n, line[i:]))
                    break
            elif lang == "psm":
                if ch == ";":
                    comments.append((n, line[i:]))
                    break
            else:
                if ch in "\"'" and (prev.isspace() or prev in "=([{:,$"):
                    quote = ch
                elif ch == "#" and (prev.isspace() or i == 0) and \
                        not (lang == "make" and prev == "\\"):
                    comments.append((n, line[i:]))
                    break
            code.append(ch)
            i += 1
        out.append("".join(code))
    merged = {}
    for n, c in comments:
        merged[n] = merged.get(n, "") + c
    return sorted(merged.items()), "\n".join(out)


def scan_py(text):
    comments, drop = [], set()
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return [], text
    lines = text.split("\n")
    for t in toks:
        if t.type == tokenize.COMMENT:
            n = t.start[0]
            if n == 1 and t.string.startswith("#!"):
                continue
            comments.append((n, t.string))
            drop.add((n, t.start[1]))
    out = []
    for n, line in enumerate(lines, 1):
        cut = [c for (m, c) in drop if m == n]
        out.append(line[:cut[0]] if cut else line)
    return comments, "\n".join(out)


def py_tokens(text):
    skip = {tokenize.COMMENT, tokenize.NL, tokenize.ENCODING}
    toks = tokenize.generate_tokens(io.StringIO(text).readline)
    return [(t.type, t.string) for t in toks if t.type not in skip]


def licence_block(comments, code):
    lines = code.split("\n")
    block = []
    for n, c in comments:
        if n != len(block) + 1 or lines[n - 1].strip():
            break
        block.append((n, c))
    if any(LICENCE.search(c) for _, c in block):
        return {n for n, _ in block}
    return set()


def counted(path, text, lang):
    comments, code = scan(text, lang)
    skip = licence_block(comments, code)
    lines = code.split("\n")
    keep = []
    for n, c in comments:
        if n in skip or ALLOWED.search(c):
            continue
        if SECTION.match(c) and not lines[n - 1].strip():
            continue
        if lang == "make" and c.startswith("##"):
            continue
        keep.append((n, c))
    return keep


def load_config():
    with open(CONFIG) as f:
        return json.load(f)


def doc_listings():
    """Source files the docs include verbatim: their comments are the
    listing annotations and stay."""
    found = set()
    for d, _, fs in os.walk(os.path.join(ROOT, "docs")):
        for f in fs:
            if not f.endswith(".adoc"):
                continue
            p = os.path.join(d, f)
            for m in re.finditer(r"include::([^\[\]]+)\[", open(p).read()):
                t = os.path.normpath(os.path.join(d, m.group(1)))
                if not t.endswith(".adoc") and os.path.isfile(t):
                    found.add(os.path.relpath(t, ROOT))
    return found


def scope(cfg, paths=None):
    files = subprocess.run(["git", "ls-files", *(paths or [])], cwd=ROOT,
                           capture_output=True, text=True,
                           check=True).stdout.split()
    listings = doc_listings()
    for f in files:
        if f in listings or any(fnmatch.fnmatch(f, g)
                                for g in cfg["exclude"]):
            continue
        p = os.path.join(ROOT, f)
        if not os.path.isfile(p):
            continue
        try:
            text = open(p).read()
        except UnicodeDecodeError:
            continue
        lang = lang_of(f, text)
        if lang:
            yield f, text, lang


def counts(cfg, paths=None):
    return {f: counted(f, t, l) for f, t, l in scope(cfg, paths)}


def cmd_check(args):
    cfg = load_config()
    base = cfg["baseline"]
    bad, loose = [], []
    for f, cs in counts(cfg).items():
        allowed = base.get(f, 0)
        if len(cs) > allowed:
            bad.append((f, len(cs), allowed, cs))
        elif len(cs) < allowed:
            loose.append((f, len(cs), allowed))
    for f, n, allowed, cs in bad:
        print(f"{f}: {n} comment lines, baseline {allowed}")
        for line, c in cs[:5]:
            print(f"  {f}:{line}: {c.strip()[:100]}")
    if loose:
        print(f"{len(loose)} files are below their baseline; run "
              "'scripts/lint_comments.py update' to ratchet it down")
    if bad:
        print("Comments are not allowed: delete tautologies, move decisions "
              "to docs/adr/, file defects in TODO.md")
        return 1
    return 2 if (loose and args.strict) else 0


def cmd_update(args):
    cfg = load_config()
    old = cfg["baseline"]
    new = {f: len(cs) for f, cs in sorted(counts(cfg).items()) if cs}
    up = [f for f in new if new[f] > old.get(f, 0)]
    if up and not args.allow_increase:
        for f in up:
            print(f"{f}: {old.get(f, 0)} -> {new[f]}")
        print("baseline would increase; use --allow-increase")
        return 1
    cfg["baseline"] = new
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    print(f"baseline: {sum(old.values())} -> {sum(new.values())} comment "
          f"lines in {len(new)} files")
    return 0


def cmd_list(args):
    for f, cs in counts(load_config(), args.paths).items():
        for n, c in cs:
            print(f"{f}:{n}: {c.rstrip()}")
    return 0


def cmd_stats(args):
    cfg = load_config()
    tot_c = tot_w = 0
    rows = []
    for f, t, l in scope(cfg, args.paths):
        cs = counted(f, t, l)
        if not cs:
            continue
        code = scan(t, l)[1].split("\n")
        whole = sum(1 for n, _ in cs if not code[n - 1].strip())
        rows.append((len(cs), whole, f))
        tot_c += len(cs)
        tot_w += whole
    for c, w, f in sorted(rows, reverse=True):
        print(f"{c:6} {w:6}  {f}")
    print(f"{tot_c:6} {tot_w:6}  total: comment lines, whole-line comments "
          f"(lines shed by deleting every comment: {tot_w})")
    return 0


def cmd_equiv(args):
    names = subprocess.run(["git", "diff", "--name-only", args.rev, "--",
                            *args.paths], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.split()
    fails = 0
    for f in names:
        p = os.path.join(ROOT, f)
        if not os.path.isfile(p):
            continue
        new = open(p, errors="replace").read()
        r = subprocess.run(["git", "show", f"{args.rev}:{f}"], cwd=ROOT,
                           capture_output=True, text=True)
        if r.returncode:
            continue
        old, lang = r.stdout, lang_of(f, new)
        if lang is None:
            print(f"{f}: not a source file, check by hand")
            continue
        if lang == "py":
            try:
                same = py_tokens(old) == py_tokens(new)
            except (tokenize.TokenError, SyntaxError) as e:
                same = False
                print(f"{f}: {e}")
        else:
            norm = lambda s: [" ".join(re.findall(r"\w+|\S", x)) for x in
                              scan(s, lang)[1].split("\n") if x.strip()]
            a, b = norm(old), norm(new)
            same = a == b
            if not same:
                for i, (x, y) in enumerate(zip(a, b)):
                    if x != y:
                        print(f"{f}: code differs\n  - {x}\n  + {y}")
                        break
                else:
                    print(f"{f}: code lines {len(a)} -> {len(b)}")
        if not same:
            fails += 1
            if lang == "py":
                print(f"{f}: code tokens differ")
    print(f"{len(names)} files changed, {fails} with code changes")
    return 1 if fails else 0


BANNER = re.compile(r"^( *)// -- (.*?) -{4,}$")


def cmd_banners(args):
    bad = 0
    for f in args.paths:
        lines = open(f, encoding="utf8").read().split("\n")
        out = []
        for line in lines:
            m = BANNER.match(line)
            if m:
                head = f"{m.group(1)}// -- {m.group(2)} "
                line = head + "-" * max(4, 80 - len(head))
            out.append(line)
        if out != lines:
            bad += 1
            if args.check:
                print(f"{f}: section banner not padded to column 80")
            else:
                open(f, "w", encoding="utf8").write("\n".join(out))
    return 1 if bad and args.check else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--strict", action="store_true",
                   help="also fail when the baseline is looser than the tree")
    u = sub.add_parser("update")
    u.add_argument("--allow-increase", action="store_true")
    for name in ("list", "stats"):
        s = sub.add_parser(name)
        s.add_argument("paths", nargs="*")
    b = sub.add_parser("banners")
    b.add_argument("--check", action="store_true")
    b.add_argument("paths", nargs="*")
    e = sub.add_parser("equiv")
    e.add_argument("rev")
    e.add_argument("paths", nargs="*")
    args = ap.parse_args()
    fn = {"check": cmd_check, "update": cmd_update, "list": cmd_list,
          "stats": cmd_stats, "equiv": cmd_equiv,
          "banners": cmd_banners}.get(args.cmd or "check")
    if args.cmd is None:
        args.strict = False
    sys.exit(fn(args))


if __name__ == "__main__":
    main()

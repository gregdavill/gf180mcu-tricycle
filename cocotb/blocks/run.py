# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause

import argparse
import copy
import importlib.util
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIB = HERE.parent / "lib"
BUILD = HERE / "build"
sys.path[:0] = [str(LIB)] + sorted(str(p.parent) for p in HERE.glob("*/cfg.py"))

TEST_DEF = re.compile(r"^@(?:cocotb\.test|block_test)\b[^\n]*\n(?:@[^\n]*\n)*async def (\w+)", re.M)


def load_cfg(block):
    spec = importlib.util.spec_from_file_location(f"cfg_{block}", HERE / block / "cfg.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def all_blocks():
    return sorted(p.parent.name for p in HERE.glob("*/cfg.py"))


def outcome(xml_path):
    try:
        cases = ET.parse(xml_path).getroot().findall(".//testcase")
    except (OSError, ET.ParseError):
        return "error"
    if not cases:
        return "error"
    if any(c.find("failure") is not None or c.find("error") is not None for c in cases):
        return "fail"
    if all(c.find("skipped") is not None for c in cases):
        return "skip"
    return "pass"


class Variant:
    def __init__(self, block, cfg, name, spec):
        self.block = block
        self.cfg = cfg
        self.name = name
        self.label = block if not name else f"{block}-{name}"
        self.parameters = spec.get("parameters", {})
        self.rdl_params = spec.get("rdl", {})
        self.env = {k: str(v) for k, v in spec.get("env", {}).items()}
        self.build_dir = BUILD / self.label
        self.runner = None

    def build(self, waves):
        from cocotb_tools.runner import get_runner
        import ral
        rdl_block = getattr(self.cfg, "RDL", self.block)
        if rdl_block:
            ral.generate(rdl_block, self.build_dir / "ral", self.rdl_params)
        runner = get_runner("icarus")
        runner.build(
            sources=[ROOT / s for s in self.cfg.SOURCES],
            hdl_toplevel=self.cfg.TOPLEVEL,
            parameters=self.parameters,
            defines=getattr(self.cfg, "DEFINES", {}),
            includes=[ROOT / i for i in getattr(self.cfg, "INCLUDES", [])],
            build_dir=self.build_dir,
            timescale=("1ns", "1ps"),
            waves=waves,
            always=True,
            log_file=self.build_dir / "build.log",
        )
        self.runner = runner

    def tests(self):
        module = HERE / self.block / f"test_{self.block}.py"
        return TEST_DEF.findall(module.read_text())

    def run(self, name, waves):
        test_dir = self.build_dir / "tests" / name
        test_dir.mkdir(parents=True, exist_ok=True)
        xml = test_dir / "results.xml"
        xml.unlink(missing_ok=True)
        for old in test_dir.glob("coverage_*.yml"):
            old.unlink()
        env = dict(self.env)
        env.update({
            "RAL_PATH": str(self.build_dir / "ral"),
            "COV_DIR": str(test_dir),
            "BLOCK_VARIANT": self.name,
        })
        args = list(getattr(self.cfg, "PLUSARGS", []))
        if waves:
            args.append(f"+dumpfile_path={test_dir / (self.cfg.TOPLEVEL + '.fst')}")
        try:
            copy.copy(self.runner).test(
                hdl_toplevel=self.cfg.TOPLEVEL,
                test_module=f"test_{self.block}",
                test_dir=test_dir,
                results_xml=str(xml),
                log_file=test_dir / "sim.log",
                test_filter=rf"^test_{self.block}\.{name}$",
                extra_env=env,
                plusargs=args,
                waves=waves,
            )
        except BaseException as e:
            if not xml.exists():
                with open(test_dir / "sim.log", "a") as f:
                    f.write(f"runner: {e!r}\n")
        return outcome(xml)


def variants(blocks):
    out = []
    for b in blocks:
        cfg = load_cfg(b)
        for name, spec in getattr(cfg, "VARIANTS", {"": {}}).items():
            out.append(Variant(b, cfg, name, spec))
    return out


def report():
    from cocotb_coverage.coverage import merge_coverage
    import yaml
    import cov
    files = []
    for p in sorted(BUILD.glob("*/tests/*/coverage_*.yml")):
        try:
            if yaml.safe_load(p.read_text()):
                files.append(str(p))
        except (OSError, yaml.YAMLError):
            print(f"skipping unreadable {p}")
    if not files:
        print("no coverage files")
        return
    merged = BUILD / "coverage.yml"
    merge_coverage(lambda *_: None, str(merged), *files)
    db = yaml.safe_load(merged.read_text())
    lines = []
    cov.summarize(db, out=lines.append)
    text = "\n".join(lines)
    (BUILD / "coverage.txt").write_text(text + "\n")
    print(text)
    print(f"\ncoverage: {merged} ({len(files)} test databases), {BUILD / 'coverage.txt'}")


def main():
    ap = argparse.ArgumentParser(description="Build and run the block-level cocotb tests")
    ap.add_argument("blocks", nargs="*", help="blocks (default: every cocotb/blocks/*/cfg.py)")
    ap.add_argument("-j", "--jobs", type=int, default=int(os.getenv("SIM_JOBS") or os.cpu_count() or 1))
    ap.add_argument("-k", "--filter", default=os.getenv("TESTS", ""), help="regex on <block>.<test>")
    ap.add_argument("--waves", action="store_true", default=bool(int(os.getenv("WAVES", "0") or 0)))
    ap.add_argument("--report", action="store_true", help="only merge and print the coverage")
    ap.add_argument("--list", action="store_true", help="list the tests")
    args = ap.parse_args()
    os.environ.pop("COCOTB_TEST_FILTER", None)

    if args.report:
        report()
        return
    vs = variants(args.blocks or all_blocks())
    if args.list:
        for v in vs:
            for t in v.tests():
                print(f"{v.label}.{t}")
        return

    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        futs = {ex.submit(v.build, args.waves): v for v in vs}
        failed = []
        for fut in as_completed(futs):
            try:
                fut.result()
            except BaseException as e:
                failed.append(futs[fut])
                print(f"BUILD FAIL {futs[fut].label}: {e!r} ({futs[fut].build_dir / 'build.log'})")
    vs = [v for v in vs if v not in failed]
    jobs = [(v, t) for v in vs for t in v.tests() if re.search(args.filter, f"{v.label}.{t}")]
    print(f"Built {len(vs)} harnesses in {time.monotonic() - t0:.0f} s; running {len(jobs)} tests "
          f"on {args.jobs} workers", flush=True)
    lock = threading.Lock()
    results = []

    def one(v, t):
        s = time.monotonic()
        r = v.run(t, args.waves)
        dt = time.monotonic() - s
        with lock:
            print(f"{r.upper():5} {dt:6.1f} s  {v.label}.{t}", flush=True)
        return v, t, r

    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        for fut in as_completed([ex.submit(one, v, t) for v, t in jobs]):
            results.append(fut.result())
    counts = {k: sum(1 for *_, r in results if r == k) for k in ("pass", "fail", "skip", "error")}
    print(f"\nTESTS={len(results)} PASS={counts['pass']} FAIL={counts['fail']} SKIP={counts['skip']} "
          f"ERROR={counts['error']} BUILD_FAIL={len(failed)}  wall {time.monotonic() - t0:.0f} s")
    for v, t, r in sorted(results, key=lambda x: (x[0].label, x[1])):
        if r in ("fail", "error"):
            print(f"  {r}: {v.label}.{t} ({v.build_dir / 'tests' / t / 'sim.log'})")
    print()
    report()
    if counts["fail"] or counts["error"] or failed:
        sys.exit(1)


if __name__ == "__main__":
    main()

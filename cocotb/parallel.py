# SPDX-FileCopyrightText: © 2026 Greg Davill <greg.davill@gmail.com>
# SPDX-License-Identifier: BSD-3-Clause
import copy
import json
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

TEST_DEF = re.compile(r"^@cocotb\.test\([^\n]*\)\n(?:@[^\n]*\n)*async def (\w+)", re.M)


def test_names(module_path):
    return TEST_DEF.findall(Path(module_path).read_text())


def outcome(xml_path):
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError):
        return "error"
    cases = root.findall(".//testcase")
    if not cases:
        return "error"
    if any(c.find("failure") is not None or c.find("error") is not None for c in cases):
        return "fail"
    if all(c.find("skipped") is not None for c in cases):
        return "skip"
    return "pass"


def run(runner, jobs, module_path, hdl_toplevel, build_dir, plusargs, waves, test_filter):
    module = Path(module_path).stem
    os.environ.pop("COCOTB_TEST_FILTER", None)
    names = [n for n in test_names(module_path)
             if not test_filter or re.search(test_filter, f"{module}.{n}")]
    root = Path(build_dir).resolve() / "tests"
    times_file = Path(build_dir).resolve() / "test_times.json"
    try:
        last = json.loads(times_file.read_text())
    except (OSError, ValueError):
        last = {}
    names.sort(key=lambda n: -last.get(n, 0.0))
    lock = threading.Lock()

    def one(name):
        test_dir = root / name
        test_dir.mkdir(parents=True, exist_ok=True)
        xml = test_dir / "results.xml"
        xml.unlink(missing_ok=True)
        args = list(plusargs)
        if waves:
            args.append(f"+dumpfile_path={test_dir / (hdl_toplevel + '.fst')}")
        t0 = time.monotonic()
        try:
            copy.copy(runner).test(
                hdl_toplevel=hdl_toplevel,
                test_module=f"{module},",
                plusargs=args,
                waves=waves,
                build_dir=build_dir,
                test_dir=test_dir,
                results_xml=str(xml),
                log_file=test_dir / "sim.log",
                test_filter=rf"^{module}\.{name}$",
            )
        except BaseException as e:
            if not xml.exists():
                with open(test_dir / "sim.log", "a") as f:
                    f.write(f"runner: {e!r}\n")
        dt = time.monotonic() - t0
        result = outcome(xml)
        with lock:
            print(f"{result.upper():5} {dt:7.1f} s  {name}  ({test_dir / 'sim.log'})", flush=True)
        return name, result, dt

    print(f"Running {len(names)} tests on {jobs} workers", flush=True)
    t0 = time.monotonic()
    results = []
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        for fut in as_completed([ex.submit(one, n) for n in names]):
            results.append(fut.result())
    wall = time.monotonic() - t0

    last.update({n: dt for n, _, dt in results})
    times_file.write_text(json.dumps(last, indent=1, sort_keys=True))
    counts = {k: sum(1 for _, r, _ in results if r == k) for k in ("pass", "fail", "skip", "error")}
    cpu = sum(dt for _, _, dt in results)
    print(f"TESTS={len(results)} PASS={counts['pass']} FAIL={counts['fail']} "
          f"SKIP={counts['skip']} ERROR={counts['error']}  "
          f"wall {wall:.0f} s, sum of test times {cpu:.0f} s", flush=True)
    for n, r, _ in sorted(results):
        if r in ("fail", "error"):
            print(f"  {r}: {n} ({root / n / 'sim.log'})")
    if counts["fail"] or counts["error"]:
        sys.exit(1)

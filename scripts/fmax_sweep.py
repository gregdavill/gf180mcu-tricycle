#!/usr/bin/env python3
"""Report the setup-limited fmax of a routed LibreLane run per STA corner.

Usage (inside the Nix shell):
    python3 scripts/fmax_sweep.py [RUN_DIR] [CORNER ...]

Reports two numbers per corner: "all" includes the chip I/O paths with
the SDC I/O delays, "reg2reg" is core logic only.

Defaults: the latest run in librelane/runs, corners max_ss_125C_3v00 and
nom_tt_025C_3v30. Takes the libraries, netlist and SPEF that
OpenROAD.STAPostPNR used for each corner from its sta.log.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    args = sys.argv[1:]
    if args and Path(args[0]).is_dir():
        run = Path(args.pop(0))
    else:
        run = sorted((ROOT / "librelane" / "runs").glob("RUN_*"))[-1]
    corners = args or ["max_ss_125C_3v00", "nom_tt_025C_3v30"]

    sta_step = sorted(run.glob("*-openroad-stapostpnr"))[-1]
    for corner in corners:
        cdir = sta_step / corner
        log = (cdir / "sta.log").read_text()
        libs = re.findall(r"Reading cell library for the '[^']+' corner at '([^']+)'", log)
        netlist = re.search(r"Reading top-level netlist at '([^']+)'", log).group(1)
        spef = re.search(r"Reading top-level design parasitics for the '[^']+' corner at '([^']+)'", log).group(1)

        for reg2reg in (False, True):
            run_sweep(cdir, corner, libs, netlist, spef, reg2reg)


def run_sweep(cdir, corner, libs, netlist, spef, reg2reg):
    env = dict(os.environ)
    env.update(
        FMAX_ENV=str(next(cdir.glob("_env_*.tcl"))),
        FMAX_CORNER=corner,
        FMAX_LIBS=" ".join(libs),
        FMAX_NETLIST=netlist,
        FMAX_SPEF=spef,
        FMAX_REG2REG="1" if reg2reg else "0",
    )
    p = subprocess.run(
        ["sta", "-no_splash", "-exit", str(ROOT / "scripts" / "fmax_sweep.tcl")],
        env=env, capture_output=True, text=True,
    )
    out = cdir / ("fmax_reg2reg.rpt" if reg2reg else "fmax.rpt")
    out.write_text(p.stdout + p.stderr)
    result = [l for l in p.stdout.splitlines() if l.startswith("FMAX:")]
    print("\n".join(result) if result else f"{corner}: failed, see {out}")


if __name__ == "__main__":
    main()

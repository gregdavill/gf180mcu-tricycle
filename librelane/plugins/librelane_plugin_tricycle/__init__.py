# SPDX-License-Identifier: Apache-2.0
import fnmatch
import os
from decimal import Decimal

from librelane.config import Variable
from librelane.steps import Step, StepException
from librelane.steps.odb import OdbpyStep
from librelane.steps.openroad import (
    RCX,
    DetailedPlacement,
    DetailedRouting,
    ResizerTimingPostGRT,
)

_HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class MergeTieCells(OdbpyStep):
    """
    Merge the one-per-pin tie cells that floorplanning inserts.

    The 3.3V library's only async-reset flop has a set pin as well, tied
    high, so the design has thousands of tie cells. After global placement
    this keeps one tie cell per bin of TIE_MERGE_BIN um, driving up to
    TIE_MERGE_MAX_FANOUT pins, and removes the rest. Run it with
    DESIGN_REPAIR_TIE_FANOUT off, or repair splits them again.
    """

    id = "Tricycle.MergeTieCells"
    name = "Merge Tie Cells"

    config_vars = [
        Variable(
            "TIE_MERGE_BIN",
            int,
            "Side of the square bins in which tie cells are merged.",
            default=60,
            units="µm",
        ),
        Variable(
            "TIE_MERGE_MAX_FANOUT",
            int,
            "Maximum number of pins one merged tie cell drives.",
            default=10,
        ),
    ]

    def get_script_path(self):
        return os.path.join(_HERE, "merge_tie_cells.py")

    def get_command(self):
        return super().get_command() + [
            "--bin",
            str(self.config["TIE_MERGE_BIN"]),
            "--max-fanout",
            str(self.config["TIE_MERGE_MAX_FANOUT"]),
            "--tie-cell",
            self.config["SYNTH_TIEHI_CELL"].split("/")[0],
            "--tie-cell",
            self.config["SYNTH_TIELO_CELL"].split("/")[0],
        ]


@Step.factory.register()
class TapGuardPostDPL(DetailedPlacement):
    """
    Re-legalise with one site of padding on each tap cell that sits one site
    off a tap cell in the next row, so no logic cell abuts it (PP.2, see
    docs/adr for the implant geometry).
    """

    id = "Tricycle.TapGuardPostDPL"
    name = "Tap Implant Guard (after detailed placement)"

    def get_script_path(self):
        return os.path.join(_HERE, "tap_guard_dpl.tcl")


@Step.factory.register()
class TapGuardPostGRT(ResizerTimingPostGRT):
    """
    The same guard after the last post-route legalisation, then global
    routing again.
    """

    id = "Tricycle.TapGuardPostGRT"
    name = "Tap Implant Guard (after global routing)"

    def get_script_path(self):
        return os.path.join(_HERE, "tap_guard_grt.tcl")


def _merge_vars(*groups):
    seen = set()
    out = []
    for group in groups:
        for var in group:
            if var.name not in seen:
                seen.add(var.name)
                out.append(var)
    return out


@Step.factory.register()
class RepairDesignPostDRT(DetailedRouting):
    """
    Fix max slew and max capacitance on the routed design. Extracts the
    max-RC parasitics, buffers each violating net at its driver, legalises
    with the tap guard, re-routes the nets it touched and repeats.
    """

    id = "Tricycle.RepairDesignPostDRT"
    name = "Design Rule Repair (after detailed routing)"

    config_vars = _merge_vars(
        DetailedRouting.config_vars,
        ResizerTimingPostGRT.config_vars,
        RCX.config_vars,
        [
            Variable(
                "TRI_DRV_BUFFER",
                str,
                "Buffer cell inserted at the driver of a net that violates max slew or max capacitance after detailed routing.",
                default="gf180mcu_as_sc_mcu7t3v3__buff_8",
            ),
            Variable(
                "TRI_DRV_SLEW_MARGIN_PCT",
                Decimal,
                "The detector checks max transition against MAX_TRANSITION_CONSTRAINT reduced by this much, so nets that pass after the repair step but fail after fill insertion are buffered too.",
                default=5,
                units="%",
            ),
            Variable(
                "TRI_DRV_PASSES",
                int,
                "Maximum extract, buffer and re-route passes.",
                default=2,
            ),
        ],
    )

    def get_script_path(self):
        return os.path.join(_HERE, "drv_repair_postdrt.tcl")

    def prepare_env(self, env, state):
        env = super().prepare_env(env, state)
        corners = [c for c in self.config["STA_CORNERS"] if c.startswith("max_")]
        ruleset = None
        for pattern, path in self.config["RCX_RULESETS"].items():
            if corners and fnmatch.fnmatch(corners[0], pattern):
                ruleset = str(path)
                break
        if ruleset is None:
            raise StepException("No RCX ruleset matches the max corners")
        env["_TRI_MAX_CORNERS"] = " ".join(corners)
        env["_TRI_RCX_RULESET"] = ruleset
        env["_TRI_RCX_MERGE_VIA"] = "1" if self.config["RCX_MERGE_VIA_WIRE_RES"] else "0"
        env["_TRI_DRV_BUFFER"] = self.config["TRI_DRV_BUFFER"]
        env["_TRI_DRV_PASSES"] = str(self.config["TRI_DRV_PASSES"])
        env["_TRI_DRV_SLEW_MARGIN_PCT"] = str(self.config["TRI_DRV_SLEW_MARGIN_PCT"])
        return env

    def run(self, state_in, **kwargs):
        corners = [c for c in self.config["STA_CORNERS"] if c.startswith("max_")]
        return super().run(state_in, corners=corners, **kwargs)

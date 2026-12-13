# 0061. cocotb and pytest are only offered in the nix shell where ghdl-bin supports the platform

Status: Accepted (recorded 2026-12-13 from code comments)

## Context

Cocotb is supported only on some platforms because of ghdl-bin (https://github.com/fossi-foundation/nix-eda/blob/main/nix/ghdl-bin.toml).

## Decision

Cocotb and pytest are added with lib.optionals (ps ? cocotb).

## Consequences

On other platforms the cocotb simulations need a different environment.

## Source

flake.nix (extra-python-packages)

"""Run a PoolManager operation script and report the unlock verdict.

    python3 -m v4delta.cli script.json

The script is a JSON object with an "ops" array. Every op is applied inside one
unlock, in order, and the run ends with the same check the PoolManager makes:
all deltas must be zero.
"""

from __future__ import annotations

import argparse
import json
import sys

from .core import SimulationError, Simulator

HANDLERS = {
    "swap": lambda s, o: s.swap(o["in"], int(o["amount_in"]), o["out"], int(o["amount_out"])),
    "modify_liquidity": lambda s, o: s.modify_liquidity(
        o["currency0"], int(o["amount0"]), o["currency1"], int(o["amount1"])
    ),
    "donate": lambda s, o: s.donate(o["currency0"], int(o["amount0"]), o["currency1"], int(o["amount1"])),
    "settle": lambda s, o: s.settle(o["currency"], int(o["amount"])),
    "take": lambda s, o: s.take(o["currency"], int(o["amount"])),
    "mint": lambda s, o: s.mint(o["currency"], int(o["amount"])),
    "burn": lambda s, o: s.burn(o["currency"], int(o["amount"])),
    "clear": lambda s, o: s.clear(o["currency"]),
}


def run(script: dict) -> dict:
    sim = Simulator()
    sim.unlock()
    for index, op in enumerate(script.get("ops", [])):
        name = op.get("op")
        if name not in HANDLERS:
            raise SimulationError(f"op #{index}: unknown operation {name!r}")
        try:
            HANDLERS[name](sim, op)
        except KeyError as exc:
            raise SimulationError(f"op #{index} ({name}): missing field {exc}") from exc
    verdict = sim.lock()
    verdict["explain"] = sim.explain()
    verdict["steps"] = len(sim.steps)
    return verdict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="v4delta", description=__doc__)
    parser.add_argument("script", help="path to the operation script JSON")
    args = parser.parse_args(argv)
    with open(args.script, "r", encoding="utf-8") as fh:
        script = json.load(fh)
    try:
        verdict = run(script)
    except SimulationError as exc:
        print(f"invalid script: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["settled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Model Uniswap v4 PoolManager deltas for a sequence of unlock operations.

The one rule this module encodes is the one the v4 docs state plainly: inside an
unlock, operations move a per-currency delta, and when the unlock ends every
delta must be zero or the whole call reverts with `CurrencyNotSettled`.

Sign convention (from the docs):
    delta < 0  the PoolManager is owed tokens; the caller must `settle`
    delta > 0  the PoolManager owes tokens; the caller must `take`

Operations that create deltas: swap, modify_liquidity, donate.
Operations that resolve them: settle, take, mint, burn, clear.

The simulator does not guess per-call revert semantics it cannot verify against
the contract; it reports the state each operation leaves behind and the final
verdict, which is the question an integrator debugging a multicall is asking.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

ZERO = "0x0000000000000000000000000000000000000000"

CREATE = "create"
RESOLVE = "resolve"


class SimulationError(Exception):
    """The script itself is malformed (unknown operation, bad argument)."""


@dataclass
class Step:
    op: str
    deltas: Dict[str, int]
    note: str = ""


@dataclass
class Simulator:
    """Track per-currency deltas across one or more unlock scopes."""

    deltas: Dict[str, int] = field(default_factory=dict)
    steps: List[Step] = field(default_factory=list)
    unlocked: bool = False
    _unlock_depth: int = 0

    # -- scope -------------------------------------------------------------

    def unlock(self) -> None:
        if self._unlock_depth:
            raise SimulationError("AlreadyUnlocked: unlock() called inside an unlock")
        self._unlock_depth = 1
        self.unlocked = True
        self._reset()
        self.steps.append(Step("unlock", {}))

    def lock(self) -> dict:
        """End the unlock and return the verdict."""
        if not self._unlock_depth:
            raise SimulationError("ManagerLocked: lock() called without an unlock")
        self._unlock_depth = 0
        self.unlocked = False
        unsettled = {c: d for c, d in self.deltas.items() if d != 0}
        self.steps.append(Step("lock", dict(self.deltas)))
        return {
            "settled": not unsettled,
            "revert": None if not unsettled else "CurrencyNotSettled",
            "unsettled": unsettled,
        }

    def _reset(self) -> None:
        self.deltas = {}

    # -- operations --------------------------------------------------------

    def _require_unlocked(self) -> None:
        if not self._unlock_depth:
            raise SimulationError("ManagerLocked: operation outside unlock()")

    def _apply(self, op: str, deltas: Dict[str, int], note: str = "") -> Dict[str, int]:
        self._require_unlocked()
        for currency, amount in deltas.items():
            self.deltas[currency] = self.deltas.get(currency, 0) + amount
            if self.deltas[currency] == 0:
                del self.deltas[currency]
        self.steps.append(Step(op, dict(self.deltas), note))
        return dict(self.deltas)

    def swap(self, currency_in: str, amount_in: int, currency_out: str, amount_out: int) -> Dict[str, int]:
        """amount_in is what the caller pays (positive number), amount_out what it receives."""
        if amount_in <= 0 or amount_out < 0:
            raise SimulationError("swap amounts must be positive (use the direction, not the sign)")
        return self._apply("swap", {currency_in: -amount_in, currency_out: +amount_out})

    def modify_liquidity(self, currency0: str, amount0: int, currency1: str, amount1: int) -> Dict[str, int]:
        """Negative when adding liquidity, positive when removing (caller's sign convention)."""
        return self._apply("modify_liquidity", {currency0: amount0, currency1: amount1})

    def donate(self, currency0: str, amount0: int, currency1: str, amount1: int) -> Dict[str, int]:
        if amount0 > 0 or amount1 > 0:
            raise SimulationError("donate only takes tokens from the caller: amounts must be <= 0")
        return self._apply("donate", {currency0: amount0, currency1: amount1})

    def settle(self, currency: str, amount: int) -> Dict[str, int]:
        """Pay tokens to the manager: resolves a negative delta."""
        if amount <= 0:
            raise SimulationError("settle amount must be positive")
        return self._apply("settle", {currency: +amount})

    def take(self, currency: str, amount: int) -> Dict[str, int]:
        """Take tokens from the manager: resolves a positive delta, or borrows."""
        if amount <= 0:
            raise SimulationError("take amount must be positive")
        return self._apply("take", {currency: -amount})

    def mint(self, currency: str, amount: int) -> Dict[str, int]:
        """Create ERC-6909 claims: creates a negative delta."""
        if amount <= 0:
            raise SimulationError("mint amount must be positive")
        return self._apply("mint", {currency: -amount})

    def burn(self, currency: str, amount: int) -> Dict[str, int]:
        """Burn ERC-6909 claims: creates a positive delta."""
        if amount <= 0:
            raise SimulationError("burn amount must be positive")
        return self._apply("burn", {currency: +amount})

    def clear(self, currency: str) -> Dict[str, int]:
        """Forfeit a positive delta without taking the tokens."""
        current = self.deltas.get(currency, 0)
        if current <= 0:
            raise SimulationError(f"clear on {currency} needs a positive delta, found {current}")
        return self._apply("clear", {currency: -current})

    # -- reporting ---------------------------------------------------------

    def outstanding(self) -> Dict[str, int]:
        return {c: d for c, d in self.deltas.items() if d != 0}

    def explain(self) -> List[str]:
        """Plain-language reading of the final state."""
        out = []
        for currency, delta in sorted(self.outstanding().items()):
            if delta < 0:
                out.append(
                    f"{currency}: manager is owed {-delta} - the caller must settle {-delta} before the unlock ends"
                )
            else:
                out.append(
                    f"{currency}: manager owes {delta} - the caller must take {delta}, burn it, or clear it"
                )
        return out

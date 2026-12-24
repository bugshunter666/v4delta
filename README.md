# v4delta

Predict why a Uniswap v4 multicall reverts with `CurrencyNotSettled` — offline, before you fork a chain or bisect transactions.

Inside `PoolManager.unlock`, every operation moves a per-currency delta. When the unlock ends, every delta must be zero; if one is not, the whole call reverts. The revert tells you a currency is unsettled. It does not tell you which operation left it that way, or by how much. `v4delta` replays your operation sequence and shows the delta after every step.

## What it models

The documented delta rules from the v4 docs (`unlock-callback-and-deltas`):

| Operation | Effect on the delta |
| --- | --- |
| `swap` | input currency negative, output currency positive |
| `modify_liquidity` | negative when adding, positive when removing |
| `donate` | negative for both currencies |
| `settle` | positive (resolves what the caller owes) |
| `take` | negative (resolves what the manager owes, or borrows) |
| `mint` | negative (ERC-6909 claims) |
| `burn` | positive (ERC-6909 claims) |
| `clear` | zeroes a positive delta |

Sign convention: **negative** means the manager is owed tokens and the caller must settle; **positive** means the manager owes tokens and the caller must take, burn, or clear them.

## Usage

```bash
make test
python3 -m v4delta.cli examples/missing_settle.json
```

The script is JSON: a list of operations applied inside one unlock, in order.

```json
{"ops": [
  {"op": "swap", "in": "0x0...", "amount_in": 1000000000000000000,
                 "out": "0x833...", "amount_out": 2400000000},
  {"op": "settle", "currency": "0x0...", "amount": 1000000000000000000}
]}
```

Output:

```json
{
  "settled": false,
  "revert": "CurrencyNotSettled",
  "unsettled": {"0x833...": 2400000000},
  "explain": ["0x833...: manager owes 2400000000 - the caller must take 2400000000, burn it, or clear it"],
  "steps": 4
}
```

Exit code is 0 when the unlock would settle and 1 when it would revert, so the check drops into CI next to your fork tests.

## What it does not do

* It does not execute Solidity or simulate pool state, price impact, tick crossings or rounding. Feed it the deltas your calls actually produce.
* It does not model per-call revert semantics beyond the scope and settlement rules it can state exactly (`ManagerLocked`, `AlreadyUnlocked`, `CurrencyNotSettled`, and the argument checks). Exact `DeltaNotNegative` / `DeltaNotPositive` reproduction against `PoolManager.sol` is the next step, and it needs the contract source as the reference, not memory.

## Why it exists

`CurrencyNotSettled` is the most reported integration failure in v4: 79 GitHub issues mention it across repositories. The existing tooling around v4 covers hook permissions (six static analysers), error selectors (the docs' troubleshooting table), and full fork simulation. Nothing answers "which step of my multicall left a currency unsettled, and by how much" without a chain.

## License

MIT.

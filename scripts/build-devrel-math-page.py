#!/usr/bin/env python3
"""Build the evidence manifest for the DevRel math and fee corrections.

Since 2026-11-28 the page itself (docs/en/resources/devrel-edits/
math-and-fee-corrections.mdx) is a hand-written table, one line per fix, and
this script no longer writes it. The manifest still records, for every entry,
the pinned sources, rounding rules, edge cases, test vectors and status.

Inputs:
  - this file's ENTRIES spec (the analysis, written by hand)
  - git history of this repository
  - public/tino-changes/evidence/devrel-maths-audit-2026-11-27/vectors.json
    (written by scripts/check-devrel-maths.py)

Outputs:
  - public/tino-changes/evidence/devrel-maths-audit-2026-11-27/manifest.json

Usage (from the repo root):
  py scripts/check-devrel-maths.py
  py scripts/build-devrel-math-page.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PAGE = Path("docs/en/resources/devrel-edits/math-and-fee-corrections.mdx")
EVIDENCE = Path("public/tino-changes/evidence/devrel-maths-audit-2026-11-27")
VECTORS = EVIDENCE / "vectors.json"
MANIFEST = EVIDENCE / "manifest.json"

AMM = "https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src"
AMM_OLD = "https://github.com/raydium-io/raydium-amm/blob/c613c87c41edbe21112c9b8341774a70009c6d7b/program/src"
CP = "https://github.com/raydium-io/raydium-cp-swap/blob/3d69122790e97cd6aff24e8ba95940793773f58c/programs/cp-swap/src"
CL = "https://github.com/raydium-io/raydium-clmm/blob/6d7a0f82d2f293c553c69aaf943377367c6c4cc6/programs/amm/src"
SDK = "https://github.com/raydium-io/raydium-sdk-V2/blob/32a184eb0aea15ddbb485e24a1a73d3723fd94d6/src"
SDK87 = "https://github.com/raydium-io/raydium-sdk-V2/blob/44d856ae7cfd2a25fa3b62724a564502978d7589/src"
IDL = "https://github.com/raydium-io/raydium-idl/blob/e7e0c96fe77bcf6a020b84a44c47a722aac8e359"
CPI = "https://github.com/raydium-io/raydium-cpi/blob/115df2779d53bacc7db9d0be2773a4b48a6d372b"

# Commit each pass started from (the parent of its first commit).
BASE = {
    "amm": "d6526b64",  # parent of fc35b844, the 2026-11-20 AMM v4 pass
    "cpmm": "68f5fdaf",  # stated in the CPMM record
    "clmm": "98a7fbc0",  # parent of 560eb409
    "uflow": "c9b105a1",  # parent of 6bbd9f3a
}

RECORD_NAMES = {
    "amm-v4-docs-updates": "AMM v4 docs updates",
    "cpmm-docs-updates": "CPMM docs updates",
    "clmm-docs-updates": "CLMM docs updates",
    "user-flow-docs-updates": "User-flow docs updates",
}

# English files with uncommitted edits when this audit started (git status, 2026-11-27).
PRE_AUDIT_DIRTY = {f"docs/en/{p}.mdx" for p in """
algorithms/slippage-and-price-impact index integration-guides/aggregator products/amm-v4/code-demos products/amm-v4/fees
products/clmm/code-demos products/cpmm/code-demos products/cpmm/fees products/cpmm/instructions products/farm-staking/code-demos
products/launchlab/code-demos products/launchlab/curve-rules products/launchlab/tips-and-gotchas/lp-fee-distribution
products/routing/code-demos products/stable/code-demos quick-start/deploy-cpmm-pool quick-start/index quick-start/swap-from-cli
reference/token-2022-support resources/devrel-edits/amm-v4-docs-updates resources/devrel-edits/clmm-docs-updates
resources/devrel-edits/cpmm-docs-updates resources/devrel-edits/sdk-edits/create-pool resources/devrel-edits/user-flow-docs-updates
sdk-api/typescript-sdk solana-fundamentals/rent-and-reclaimable-rent solana-fundamentals/toolchain
""".split()}

# English product and reference files this audit edited.
AUDIT_EDITED = {f"docs/en/{p}.mdx" for p in "products/amm-v4/math products/amm-v4/fees reference/glossary products/clmm/math products/launchlab/vesting".split()}

PENDING = "Pending Raydium smart-contract engineering review"
OBSERVED = "Dated mainnet observation; not re-observed in this audit"
ARITH = "Arithmetic reproduced; inputs are stated assumptions"
UNREVIEWED_CLOSED = "Interface-verified only (closed-source program); pending engineering review"


def S(file, heading, now_heading=None, base=None, label=None):
    return {"file": file, "heading": heading, "now_heading": now_heading or heading, "base": base, "label": label}


ENTRIES = [
    # ------------------------------------------------------------------ AMM v4
    dict(
        id="MATH-AMMV4-001",
        title="Protocol PnL settlement and its effect on `k`",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Math, Settlement step](/docs/en/products/amm-v4/math#settlement-step-pnl)",
        classification="Economic and fee-accounting semantic correction; likely mathematical defect in the old text; one sentence of the new text modified during this audit",
        sources=f"[processor.rs L159–281](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L159-L281) (`calc_take_pnl`) · [L1495–1532](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1495-L1532) (`WithdrawPnl` baseline reset) · [math.rs L50–104](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/math.rs#L50-L104) · [state.rs L737–745](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/state.rs#L737-L745)",
        units="Reserves normalised to `sys_decimal_value = 10^max(pc_decimals, coin_decimals)` before the square root; booked amounts restored to each mint's own units",
        denominator="`pnl_numerator / pnl_denominator`, default `12 / 100`, per pool, admin-settable with `SetParams`",
        rounding="`U256` for `calc_pnl_x × calc_pnl_y × x / y`; `integer_sqrt` floors; `y2`, restoration and the PnL multiplication all floor",
        edges="Books nothing unless both restored PnL amounts are non-zero, then still resets the baseline to the current reserves, so that growth is never booked. Fails with `CalcPnlError` if `x · y` is below the baseline product. The seeded random histories found no path where `x2 > x` (a `checked_sub` panic).",
        derivation=r"""Let the baseline be `(x₀, y₀)` with `k₀ = x₀y₀`, the current reserves `(x₁, y₁)` with `k₁ = x₁y₁`, `α = pnl_numerator / pnl_denominator` and `r = √(k₁/k₀)`. The program sets `x₂ = √(k₀ · x₁/y₁) = x₁/r` and `y₂ = y₁/r`, the reserves at today's ratio with the old `k`. It books `α(x₁ − x₂)` and `α(y₁ − y₂)`. The settled reserves are `x₁(1 − α + α/r)` and `y₁(1 − α + α/r)`, so:

```text
k_s = k₀ · (α + (1 − α) · r)²
√k_s − √k₀ = (1 − α) · (√k₁ − √k₀)                       exactly α of the growth in √k
k₁ − k_s   = α(k₁ − k₀) + α(1 − α) · k₀ · (r − 1)²        more than α of the growth in k
share of k-growth removed = α + α(1 − α)(r − 1)/(r + 1)
```

The 2026-11-20 sentence "`k` shrinks … by `pnl_numerator / pnl_denominator` of the growth" is therefore exact for `√k`, not for `k`. Under the defaults the removed share of `k`-growth is 12.0003% at 0.01% growth, 12.03% at 1%, 12.25% at 10%, 13.81% at 100% and 15.52% at 300%. The integer code then floors every booked amount, so it books slightly less than this ideal. This audit replaced the sentence on the Math page with the closed form above.""",
        evidence="Source-inspected at the pinned commit, which is also the 2026-11-27 upstream HEAD. Numerically reproduced with an exact-integer port: the worked example, both reserve orientations with 6/9 and 9/6 decimals, a dust case, a below-baseline case and 2,000 seeded random swap histories.",
        not_available="No deployed-binary or hash comparison, so source/deployment equivalence is not established. No on-chain simulation.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## Settlement step (PnL)")],
    ),
    dict(
        id="MATH-AMMV4-002",
        title="Fee convention: the 0.03% protocol and 0.22% LP figures are economic equivalents",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Math, Fee convention](/docs/en/products/amm-v4/math#fee-convention) · [Fees, The one published tier](/docs/en/products/amm-v4/fees#the-one-published-tier) · [Overview, How AMM v4 differs from CPMM](/docs/en/products/amm-v4/overview#how-amm-v4-differs-from-cpmm)",
        classification="Economic and fee-accounting semantic correction; unsupported empirical claim removed (2026-11-23); point-in-time observation (2026-11-20 sample)",
        sources=f"[processor.rs L199–254](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L199-L254) · [state.rs L455–461](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/state.rs#L455-L461) · [processor.rs L2689–2696](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L2689-L2696) (`SetParams` fee update)",
        units="Fractions of swap volume",
        denominator="`swap_fee_numerator / swap_fee_denominator = 25 / 10_000`; `pnl_numerator / pnl_denominator = 12 / 100`",
        rounding="Not applicable to the equivalence itself; see MATH-AMMV4-001 for the booked amounts",
        edges="Settlement timing: the protocol share is measured over all growth since the last baseline, so it is not attributable to individual swaps.",
        derivation=r"""For a small swap with gross input `Δx` the fee `f·Δx` raises the pool's value by about `f·Δx`. Settlement takes `α` of each reserve's growth, which to first order is worth `α·f·Δx`. With `f = 0.25%` and `α = 12%` that is `0.03%` of volume to the protocol and `0.22%` (`0.25% × 88%`) to LPs. The equality is first-order: it holds in the limit of small growth between settlements and before integer rounding (MATH-AMMV4-001). The worked example confirms it to six digits: the booked 299,401 pc and 150,000 coin are worth 598,803 pc units at the post-swap price, the same as 12% of the 2,500,000-unit coin fee.

On 2026-11-23 the editorial pass removed the claim that "a handful of legacy pools use non-default fees", which no retained evidence supported. The 2026-11-20 sample found default values in all 3,559 AMM v4 pools on the five highest-TVL API pages; that is a dated observation, not a protocol rule, because `SetParams` can change any pool's fees.""",
        evidence="Source-inspected. Economic equivalence numerically reproduced on the worked example. The 3,559-pool sample is the saved 2026-11-20 evidence in `public/tino-changes/evidence/amm-v4-2026-11-20/`; it was not re-run.",
        not_available="No per-pool fee census beyond the 2026-11-20 sample.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## Fee convention"), S("products/amm-v4/fees", "## The one published tier")],
    ),
    dict(
        id="MATH-AMMV4-003",
        title="The protocol share is booked in both tokens, from growth",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Fees, How the split is realised](/docs/en/products/amm-v4/fees#how-the-split-is-realised)",
        classification="Economic and fee-accounting semantic correction; wording modified during this audit",
        sources=f"[processor.rs L228–266](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L228-L266) · [processor.rs L1970–1975](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1970-L1975)",
        units="Native token units per mint",
        denominator="`12 / 100` of each reserve's growth; swap fee `25 / 10_000` of gross input",
        rounding="Swap fee `ceil`; booked PnL `floor`",
        edges="See MATH-AMMV4-001 for the zero guard.",
        derivation="""The old page said each swap split its fee and incremented one counter, depending on the input side. In the program a swap books nothing: the whole input, fee included, enters the vault (`processor.rs L1970–1975`). `calc_take_pnl` later books into `need_take_pnl_pc` **and** `need_take_pnl_coin` together. The 2026-11-20 text said it books "12% of the growth … in proportion to the reserves". This audit made the base explicit: 12% of each reserve's growth over the baseline re-priced at today's ratio, which is the coordinate difference the code multiplies.""",
        evidence="Source-inspected; reproduced by the port (both counters always move together or not at all).",
        not_available="None beyond MATH-AMMV4-001.",
        status=PENDING,
        sections=[S("products/amm-v4/fees", "## How the split is computed", "## How the split is realised")],
    ),
    dict(
        id="MATH-AMMV4-004",
        title="Worked example: `k` after the swap and after settlement",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Math, Worked example](/docs/en/products/amm-v4/math#worked-example)",
        classification="Worked-example arithmetic correction",
        sources=f"[processor.rs L199–254](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L199-L254) · [math.rs L289–325](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/math.rs#L289-L325)",
        units="Base units; both mints 6 decimals, so `sys_decimal_value = 10^6` and normalisation is the identity",
        denominator="Swap fee `25 / 10_000`; PnL `12 / 100`",
        rounding="Fee `ceil`; output, `isqrt`, `y2` and PnL `floor`",
        edges="None in this example; both PnL amounts are non-zero.",
        derivation="""Every intermediate, recomputed with exact integers:

```text
swap_fee          = ceil(1_000_000_000 × 25 / 10_000)                    = 2_500_000
amount_out        = floor(997_500_000 × 2e12 / (1e12 + 997_500_000))     = 1_993_011_970
reserves after    = coin 1_001_000_000_000, pc 1_998_006_988_030
k after swap      = 2_000_004_995_018_030_000_000_000
x2_power          = floor(2e24 × 1_998_006_988_030 / 1_001_000_000_000)  = 3_992_021_954_105_894_105_894_105
x2 = isqrt(...)   = 1_998_004_493_014        y2 = 1_000_998_749_998
diff_pc, diff_coin = 2_495_016, 1_250_002
pnl_pc, pnl_coin  = 299_401, 150_000
reserves settled  = pc 1_998_006_688_629, coin 1_000_999_850_000
k settled         = 2_000_004_395_616_625_705_650_000    (2.000_004_396E24 as the page shows)
idealised k_s     = 2_000_004_395_615_537_057_703_683
k if exactly 12% of k-growth removed = 2_000_004_395_615_866_400_000_000
```

The integer settlement removes 11.99998% of the `k` growth; the idealised model removes 12.0000002%. Both round to the page's `2.000_004_396E24`, so the example's figures stand. Only the sentence generalising it (MATH-AMMV4-001) needed correcting.""",
        evidence="Numerically reproduced: every figure on the page matches the port.",
        not_available="Not run against a deployed pool.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## Worked example")],
    ),
    dict(
        id="MATH-AMMV4-005",
        title="LP value does not grow monotonically; the $1,000 visualisation",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Fees, LP fee redemption](/docs/en/products/amm-v4/fees#lp-fee-redemption) · [Fees, Visualization](/docs/en/products/amm-v4/fees#visualization-where-1000-usdc-of-volume-goes)",
        classification="Economic semantic correction; worked-example arithmetic correction; wording modified during this audit",
        sources=f"[processor.rs L257–262](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L257-L262) · [processor.rs L1975–1982](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1975-L1982)",
        units="USD in the visualisation; base units in the program",
        denominator="`25 / 10_000`, `12 / 100`",
        rounding="Not material at the visualisation's precision",
        edges="Reserves behind each LP token fall at each booking, so a holder comparing reserves across a settlement sees a drop.",
        derivation="""Each booking removes tokens from the reserves that back the LP supply, so "the value of an LP token grows monotonically" was false. Between bookings the backing grows by the whole fee; at a booking it falls by the protocol's share. The visualisation's `$0.30` is `12% × $2.50`, and `$997.50` is the after-fee input that enters the curve, not what the user receives. This audit changed "12% of that growth" to "12% of each reserve's growth" to match MATH-AMMV4-003.""",
        evidence="Source-inspected; arithmetic reproduced.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/amm-v4/fees", "## LP fee redemption"), S("products/amm-v4/fees", "## Visualization: where 1,000 USDC of volume goes")],
    ),
    dict(
        id="MATH-AMMV4-006",
        title="`WithdrawPnl`: realisation shrinks `k`, the sweep does not; what `total_pnl_*` recorded",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Fees, Collection](/docs/en/products/amm-v4/fees#collection) · [Fees, `total_pnl_*` counters](/docs/en/products/amm-v4/fees#total_pnl_-counters-historical) · [Instructions, `WithdrawPnl`](/docs/en/products/amm-v4/instructions#withdrawpnl) · [Glossary, PnL (AMM v4)](/docs/en/reference/glossary#p)",
        classification="Economic and fee-accounting semantic correction (mixed entry: the signer and destination-account changes stay on the AMM v4 record); Glossary entry corrected during this audit",
        sources=f"[processor.rs L1406–1411](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1406-L1411) · [L1495–1536](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1495-L1536) · [old processor.rs L407–418](https://github.com/raydium-io/raydium-amm/blob/c613c87c41edbe21112c9b8341774a70009c6d7b/program/src/processor.rs#L407-L418)",
        units="Native units",
        denominator="As MATH-AMMV4-001",
        rounding="As MATH-AMMV4-001",
        edges="Fails with `TakePnlError` if either counter exceeds its raw vault balance.",
        derivation="""`WithdrawPnl` runs `calc_take_pnl` first. New PnL booked there leaves the reserves, so `k` shrinks by the amount in MATH-AMMV4-001. The transfer that follows pays out `need_take_pnl_*`, which the reserves already exclude, so it changes neither `k` nor the price. The old text said the operation "does not move the curve", which is true only of the transfer. In the pre-removal program `calc_take_pnl` also added the full growth, before applying `α`, to `total_pnl_pc` / `total_pnl_coin`; they were not OpenBook fill profits. The Glossary still said they were, and still described a "0.03% protocol-fee path"; this audit rewrote that entry.""",
        evidence="Source-inspected at the current and the pre-removal commit.",
        not_available="None.",
        status=PENDING,
        sections=[
            S("products/amm-v4/fees", "## Collection"),
            S("products/amm-v4/fees", "## PnL from OpenBook (historical)", "## `total_pnl_*` counters (historical)"),
            S("products/amm-v4/instructions", "## `WithdrawPnl` / `TakePnl`", "## `WithdrawPnl`"),
        ],
    ),
    dict(
        id="MATH-AMMV4-007",
        title="Deposit and withdraw formulas and their rounding",
        product="AMM v4",
        record="amm-v4-docs-updates#the-protocol-fee-is-not-split-per-swap",
        pages="[Math, Deposit and withdraw math](/docs/en/products/amm-v4/math#deposit-and-withdraw-math) · [Instructions, State-change matrix](/docs/en/products/amm-v4/instructions#state-change-matrix)",
        classification="Missing coverage added (formula and rounding); economic semantic correction to the state-change matrix",
        sources=f"[processor.rs L1166](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1166) · [L1200–1302](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1200-L1302) · [L1741–1761](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1741-L1761) · [math.rs `InvariantToken` / `InvariantPool`](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/math.rs)",
        units="Native units; LP in `AmmInfo.lp_amount` units",
        denominator="Reserve ratios; no rate",
        rounding="Paired deposit side `ceil` (`checked_ceil_div`); minted LP, withdrawn coin and pc `floor`",
        edges="`Deposit` into `lp_amount = 0` fails with `NotAllowZeroLP`; `Withdraw` of `amount ≥ lp_amount` fails with `NotAllowZeroLP`; zero outputs fail with `InvalidInput`.",
        derivation="""The formulas follow from the pro-rata share: `deduct_pc = ceil(max_coin × pc / coin)`, `mint_lp = floor(deduct_coin × lp_amount / coin)`, `out = floor(amount × reserve / lp_amount)`, all on the reserves after settlement. Vector: depositing 10,000,000 coin into 1,000,000,007 coin / 2,000,000,011 pc pays 20,000,000 pc (floor would give 19,999,999) and mints 14,142,135 LP.""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## Deposit and withdraw math"), S("products/amm-v4/instructions", "## State-change matrix")],
    ),
    dict(
        id="MATH-AMMV4-008",
        title="Swap math: reserves, the exact-output step, the invariant and rounding",
        product="AMM v4",
        record="amm-v4-docs-updates#instruction-and-account-details",
        pages="[Math, The invariant](/docs/en/products/amm-v4/math#the-invariant) · [Math, Direct swap math](/docs/en/products/amm-v4/math#direct-swap-math-amm-path) · [Math, Precision rules](/docs/en/products/amm-v4/math#precision-rules)",
        classification="Notation correction (`amount_in_after_fee` renamed `amount_in_before_fee`); integer-rounding correction; semantic correction (no separate `k` check)",
        sources=f"[math.rs L238–366](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/math.rs#L238-L366) · [processor.rs L1843–2051](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L1843-L2051) · [L2172–2191](https://github.com/raydium-io/raydium-amm/blob/9c54069c6bd86d52cd6622705b98c274ee33ba4a/program/src/processor.rs#L2172-L2191)",
        units="Native units",
        denominator="`swap_fee_numerator / swap_fee_denominator`",
        rounding="`U128`; fee `ceil`; exact-input output `floor`; exact-output both divisions `ceil`",
        edges="Zero input or output fails with `InvalidInput`; an output at or above the reserve fails with `InsufficientFunds`.",
        derivation="""Reserves are vault balances minus `need_take_pnl_*`. Exact output: `amount_in_before_fee = ceil(in × out / (out_reserve − out))`, then `amount_in = ceil(before × D / (D − N))`. The old name `amount_in_after_fee` described the opposite quantity. `k' ≥ k` follows from flooring the output and depositing the full input; the handlers contain no separate check.""",
        evidence="Source-inspected; reproduced in the port and in the worked example.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## The invariant"), S("products/amm-v4/math", "## Direct swap math (AMM path)"), S("products/amm-v4/math", "## Precision rules")],
    ),
    dict(
        id="MATH-AMMV4-009",
        title="Historical OpenBook grid: Fibonacci steps and spread",
        product="AMM v4",
        record="amm-v4-docs-updates#the-openbook-link-is-gone",
        pages="[Math, Order-book interaction (historical)](/docs/en/products/amm-v4/math#order-book-interaction-historical)",
        classification="Historical-behaviour correction (formula); no current-program effect",
        sources=f"[old processor.rs L4848](https://github.com/raydium-io/raydium-amm/blob/c613c87c41edbe21112c9b8341774a70009c6d7b/program/src/processor.rs#L4848) · [L4923–4968](https://github.com/raydium-io/raydium-amm/blob/c613c87c41edbe21112c9b8341774a70009c6d7b/program/src/processor.rs#L4923-L4968) · [old math.rs `fibonacci`](https://github.com/raydium-io/raydium-amm/blob/c613c87c41edbe21112c9b8341774a70009c6d7b/program/src/math.rs)",
        units="Price in normalised units",
        denominator="`(trade_fee_numerator + min_separate_numerator) / trade_fee_denominator`, `30 / 10_000` by default",
        rounding="Lot-size flooring and ceiling in the old code",
        edges="Historical only; the current program rejects `MonitorStep`.",
        derivation="""The old text described constant-ratio steps and a `build_orders` function. The pre-removal source places levels at `max_bid − step × fib(i)` and `min_ask + step × fib(i)`, with `fib = 0, 1, 2, 3, 5, 8, …` (the program's own sequence, `math.rs`), outside a spread of `(trade_fee + min_separate) / denominator`. This is historical context; it was source-inspected only.""",
        evidence="Source-inspected at `c613c87`.",
        not_available="No historical transaction replay.",
        status=PENDING,
        sections=[S("products/amm-v4/math", "## Order-book interaction (historical)")],
    ),
    dict(
        id="MATH-AMMV4-010",
        title="Fee comparison table: the CLMM tier and its LP split",
        product="AMM v4",
        record="amm-v4-docs-updates#fees-can-change-after-a-pool-is-created",
        pages="[Fees, Comparison table](/docs/en/products/amm-v4/fees#comparison-table)",
        classification="Point-in-time configuration correction",
        sources="`amm-configs.csv` in `public/tino-changes/evidence/clmm-2026-11-22/` (CLMM index 1 is 0.25%)",
        units="Fractions of volume",
        denominator="`1_000_000` (CLMM)",
        rounding="Protocol and fund splits floor; LP gets the remainder",
        edges="None.",
        derivation="""CLMM index 2 is 0.05%, so the 0.25% comparison needs index 1. Its LP share is `0.25% × (1 − 12% − 4%) = 0.21%`. The tier-to-index mapping is a mainnet observation of 2026-11-22.""",
        evidence="Arithmetic reproduced; config values from the saved 2026-11-22 CLMM evidence.",
        not_available="Not re-read on-chain in this audit.",
        status=OBSERVED,
        sections=[S("products/amm-v4/fees", "## Comparison table")],
    ),
    dict(
        id="MATH-AMMV4-011",
        title="SDK quote helpers: fixed default fee and floor rounding",
        product="AMM v4 (SDK)",
        record="amm-v4-docs-updates#fees-can-change-after-a-pool-is-created",
        pages="[Fees, Integrator notes](/docs/en/products/amm-v4/fees#integrator-notes) · [Code demos, Pitfalls](/docs/en/products/amm-v4/code-demos#pitfalls)",
        classification="SDK quote behaviour (not program behaviour); integer-rounding correction",
        sources=f"[SDK liquidity.ts L1025–1210]({SDK}/raydium/liquidity/liquidity.ts#L1025-L1210), unchanged in `0.2.87-alpha` (`44d856a`)",
        units="Native units",
        denominator="SDK constant `LIQUIDITY_FEES_NUMERATOR / LIQUIDITY_FEES_DENOMINATOR = 25 / 10_000`; ignores `AmmInfo.fees`",
        rounding="SDK `computeAmountIn`: both divisions `floor`. Program: both `ceil`",
        edges="The gap matters most for small amounts: one unit out costs 3 input units on-chain and the SDK quotes 1.",
        derivation="""Vectors: for 1,993,011,970 out of the worked-example pool the program needs 1,000,000,000 in and the SDK quotes 999,999,998. For one unit out of a 1,000,000,007 / 999,999,991 pool the program needs 3 and the SDK quotes 1. A `maxAmountIn` built from the SDK quote with no slippage margin fails with `ExceededSlippage`.""",
        evidence="SDK and program source-inspected; numerically reproduced with ports of both. The SDK liquidity module is identical at `32a184e` and `44d856a`.",
        not_available="SDK not executed.",
        status=PENDING,
        sections=[S("products/amm-v4/fees", "## Integrator notes")],
    ),
    # ------------------------------------------------------------------ CPMM
    dict(
        id="MATH-CPMM-001",
        title="Live fee-tier values and the creator-fee dollar example",
        product="CPMM",
        record="cpmm-docs-updates#the-live-fee-settings",
        pages="[Fees, Rates and units](/docs/en/products/cpmm/fees#rates-and-units) · [Fees, Creator fee](/docs/en/products/cpmm/fees#creator-fee)",
        classification="Point-in-time configuration correction; worked-example arithmetic correction",
        sources=f"[config.rs L6–35]({CP}/states/config.rs#L6-L35) · [create_config.rs L32–52]({CP}/instructions/admin/create_config.rs#L32-L52) · `amm-configs.csv`, `summary.json` in `public/tino-changes/evidence/cpmm-2026-11-21/`",
        units="Rates in millionths; `create_pool_fee` in lamports",
        denominator="`FEE_RATE_DENOMINATOR_VALUE = 1_000_000`",
        rounding="Combined input fee `ceil`; creator split `floor`; protocol share of the creator fee `floor`",
        edges="A tier with `creator_fee_rate = 0` accrues nothing for an enabled pool; a pool with the fee disabled accrues nothing on any tier.",
        derivation="""The 2026-11-21 reads are observations: 25 tiers, creator rates from 500 to 21,053, share rate 50,000 on tiers 0–20 and 0 on 21–24, `create_pool_fee = 150_000_000`. They are not defaults: `CreateAmmConfig` takes the creator rate as an argument and starts the share rate at 0. The dollar example in base units, a $1,000 USDC input on tier 0 with the creator fee on the input: total fee `ceil(1e9 × 3_000 / 1e6) = 3_000_000`, creator `floor(3_000_000 × 500 / 3_000) = 500_000`, trade 2,500,000, protocol share of the creator fee `floor(500_000 × 50_000 / 1e6) = 25_000`, creator keeps 475,000: $2.50, $0.50, $0.025 and $0.475 as the page says.""",
        evidence="Arithmetic numerically reproduced. Config values from the saved 2026-11-21 RPC reads; these were multiple reads, not one common-slot snapshot.",
        not_available="Not re-observed on mainnet in this audit.",
        status=f"{OBSERVED}; arithmetic {PENDING.lower()}",
        sections=[S("products/cpmm/fees", "## Rates and units"), S("products/cpmm/fees", "## Creator fee")],
    ),
    dict(
        id="MATH-CPMM-002",
        title="Protocol share of the creator fee: resolution and rounding",
        product="CPMM",
        record="cpmm-docs-updates#the-live-fee-settings",
        pages="[Fees, Protocol share of the creator fee](/docs/en/products/cpmm/fees#protocol-share-of-the-creator-fee) · [Instructions, `CloseCreatorFeeShare`](/docs/en/products/cpmm/instructions#closecreatorfeeshare)",
        classification="Economic semantic correction (a missing override is not a zero share); integer-rounding rule made explicit",
        sources=f"[creator_fee_share.rs L36–70]({CP}/states/creator_fee_share.rs#L36-L70) · [pool.rs L198–220]({CP}/states/pool.rs#L198-L220) · [fees.rs `creator_fee_shared_amount`]({CP}/curve/fees.rs)",
        units="Base units of each token",
        denominator="`share_rate / 1_000_000`; `require_gte!(1_000_000, share_rate)` else `InvalidInput`",
        rounding="`shared = floor(creator_fee × share_rate / 1_000_000)`; the creator receives the remainder, so dust goes to the creator",
        edges="An empty or foreign-owned `CreatorFeeShare` account resolves to `AmmConfig.creator_fee_share_rate`. The share is applied at collection, to the whole accrued balance, so a rate change applies to fees already accrued.",
        derivation="""Vectors: 19 units at 5% share 0 (creator keeps 19); 20 units share 1. The protocol's part is moved from the creator counters to `protocol_fees_token_*` and stays in the vault until `CollectProtocolFee`.""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/cpmm/fees", "## Protocol share of the creator fee")],
    ),
    dict(
        id="MATH-CPMM-003",
        title="Protocol and fund collection move `min(requested, accrued)`",
        product="CPMM",
        record="cpmm-docs-updates#protocol-and-fund-collection",
        pages="[Instructions, `CollectProtocolFee`](/docs/en/products/cpmm/instructions#collectprotocolfee) · [Fees, Collection operational flow](/docs/en/products/cpmm/fees#collection-operational-flow) · [Math, Fees on the curve](/docs/en/products/cpmm/math#fees-on-the-curve)",
        classification="Fee-accounting semantic correction (mixed entry: the signer and recipient changes stay on the CPMM record)",
        sources=f"[collect_protocol_fee.rs L59–131]({CP}/instructions/admin/collect_protocol_fee.rs#L59-L131) · [lib.rs L160–182]({CP}/lib.rs#L160-L182)",
        units="Base units",
        denominator="None",
        rounding="None; `min` of two integers",
        edges="Requesting 0 collects nothing; `u64::MAX` collects everything. The counters fall by the amount moved, so the curve balance and price are unchanged.",
        derivation="""Collection lowers `raw_vault_balance` and the matching counter by the same amount, so `curve_balance = raw − counters` does not change. The old text said the counters were zeroed.""",
        evidence="Source-inspected.",
        not_available="No transaction executed.",
        status=PENDING,
        sections=[S("products/cpmm/instructions", "## `CollectProtocolFee`"), S("products/cpmm/fees", "## Collection operational flow")],
    ),
    dict(
        id="MATH-CPMM-004",
        title="`SwapBaseInput` output formula and the worked example",
        product="CPMM",
        record="cpmm-docs-updates#quotes-and-slippage",
        pages="[Math, SwapBaseInput](/docs/en/products/cpmm/math#swapbaseinput-input-exact) · [Math, Worked example](/docs/en/products/cpmm/math#worked-example)",
        classification="Confirmed mathematical defect in the old text (integer form rounded the output up); worked-example arithmetic correction",
        sources=f"[constant_product.rs L19–30]({CP}/curve/constant_product.rs#L19-L30) · [calculator.rs L95–143]({CP}/curve/calculator.rs#L95-L143) · [fees.rs]({CP}/curve/fees.rs)",
        units="Base units; both mints 6 decimals in the example",
        denominator="`1_000_000`",
        rounding="Trade fee `ceil`; protocol and fund `floor`; output `floor(Δx_net · y / (x + Δx_net))`",
        edges="`y − floor(x·y/(x+Δx_net))` equals `ceil(Δx_net·y/(x+Δx_net))`, one unit too many whenever the division is inexact.",
        derivation="""Vectors: trade fee 2,500,000, protocol 300,000, fund 100,000, output 1,993,011,970. The old form gives 1,993,011,971. The swap check product `(x + Δx_net)(y − out)` is `2.000_000_000_000_56E24`, and `k_next` with the LP fee in `curve_x` is `2.000_004_196E24`.""",
        evidence="Numerically reproduced; every figure on the page matches the port.",
        not_available="Not run against a deployed pool.",
        status=PENDING,
        sections=[S("products/cpmm/math", "## SwapBaseInput (input-exact)"), S("products/cpmm/math", "## Worked example")],
    ),
    dict(
        id="MATH-CPMM-005",
        title="What the swap's invariant check includes, and where fees are booked",
        product="CPMM",
        record="cpmm-docs-updates#quotes-and-slippage",
        pages="[Math, The invariant](/docs/en/products/cpmm/math#the-invariant) · [Math, Fee model on the swap path](/docs/en/products/cpmm/math#fee-model-on-the-swap-path) · [Math, Fees on the curve](/docs/en/products/cpmm/math#fees-on-the-curve)",
        classification="Semantic correction to an invariant statement",
        sources=f"[swap_base_input.rs L104–124, L180]({CP}/instructions/swap_base_input.rs#L104-L180) · [pool.rs L225–246, L351–395]({CP}/states/pool.rs#L225-L395)",
        units="Base units",
        denominator="`1_000_000`",
        rounding="As MATH-CPMM-004",
        edges="`InsufficientVault` if a vault holds less than its booked fees.",
        derivation="""The program checks `(x + Δx_net) · (y − Δy_swapped) ≥ x · y`, with `Δx_net` net of every input-side fee and `Δy_swapped` before any output-side creator fee. The LP share of the trade fee is in the vault but outside `Δx_net`, so it joins `x` for the next swap. Protocol and fund fees are always booked in the input token; only the creator fee can be booked in the output token.""",
        evidence="Source-inspected; check reproduced in the port.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/cpmm/math", "## The invariant"), S("products/cpmm/math", "## Fee model on the swap path")],
    ),
    dict(
        id="MATH-CPMM-006",
        title="Which side each fee is taken from",
        product="CPMM",
        record="cpmm-docs-updates#quotes-and-slippage",
        pages="[Fees, Which side of the trade the fees are taken from](/docs/en/products/cpmm/fees#which-side-of-the-trade-the-fees-are-taken-from)",
        classification="Fee-accounting semantic correction; integer-rounding rule made explicit",
        sources=f"[calculator.rs L108–118]({CP}/curve/calculator.rs#L108-L118) · [pool.rs L278–286, L343–349]({CP}/states/pool.rs#L278-L349)",
        units="Base units",
        denominator="`1_000_000`",
        rounding="Input side: `ceil` once on `trade + creator`, creator split `floor`. Output side: creator fee `ceil(gross_out × rate / 1e6)`",
        edges="`creator_fee_on`: `BothToken` is always input; `OnlyToken0` is input only for 0→1; `OnlyToken1` only for 1→0. `enable_creator_fee = false` zeroes the rate.",
        derivation="""Vectors: 1,000,000,000 in at 0.25% + 0.10% creator on the input gives total 3,500,000, creator 1,000,000, trade 2,500,000, `Δx_net` 996,500,000. On the output side at 0.05% the creator fee on a 1,993,011,970 gross output is `ceil(996,505.985) = 996,506`.

The correction itself is one bullet of the Fees page's `Rates and units` section, which said the trade fee was a share of "the relevant side (input or output, depending on `creator_fee_on`". Its complete Was and Now are quoted under [MATH-CPMM-001](#math-cpmm-001). The `Which side of the trade the fees are taken from` section was already correct and is unchanged since `68f5fdaf`.""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="None.",
        status=PENDING,
        sections=[],
    ),
    dict(
        id="MATH-CPMM-007",
        title="Combined input-fee rounding: program, SDK 0.2.85-alpha and SDK 0.2.87-alpha",
        product="CPMM (SDK)",
        record="cpmm-docs-updates#corrections-to-the-21-november-pass",
        pages="[Code demos, Swap (base-input)](/docs/en/products/cpmm/code-demos#swap-base-input) · [Slippage and price impact](/docs/en/algorithms/slippage-and-price-impact#sizing-minamountout-and-maxamountin) · [Aggregator integration](/docs/en/integration-guides/aggregator#quoting) · [Token-2022 support](/docs/en/reference/token-2022-support#transfer-fee-accounting) · [Deploy a CPMM pool](/docs/en/quick-start/deploy-cpmm-pool#what-just-happened)",
        classification="Integer-rounding correction (SDK behaviour, not program behaviour); self-correction history preserved; superseded by an upstream SDK fix",
        sources=f"[calculator.rs L108–118]({CP}/curve/calculator.rs#L108-L118) · [SDK 0.2.85 curve/calculator.ts L56–64]({SDK}/raydium/cpmm/curve/calculator.ts#L56-L64) · [SDK 0.2.87 curve/calculator.ts]({SDK87}/raydium/cpmm/curve/calculator.ts)",
        units="Base units",
        denominator="`1_000_000`",
        rounding="Program: `ceil(in × (trade + creator) / 1e6)`. SDK 0.2.85: `ceil(in × trade / 1e6) + ceil(in × creator / 1e6)`. SDK 0.2.87: same as the program",
        edges="`ceil(a) + ceil(b) − ceil(a + b)` is 0 or 1, so the 0.2.85 fee is the program's or one unit more; one input unit can be worth many output units.",
        derivation="""History, in order:

1. **2026-11-21** (commit `7be407cf`, the SDK pool-creation pass): four pages said quotes "can also differ from the program by one base unit, because the SDK rounds the trade fee and the creator fee separately". The 21 November CPMM pass wrote the same claim on Code demos ("so its output can be one unit below the program's"); that wording was never committed separately and survives only in the CPMM record.
2. **2026-11-22** (commit `6351b99e`): building a worked example showed the claim was wrong. The difference is one *input* unit of fee, which lowers the quote by that unit's worth of output. Vectors: 1,000 input units on tier 0 (0.25% + 0.05%): program fee 3, SDK 4. With equal reserves the SDK quotes 1 output unit less; with 10⁹ input to 10¹⁵ output reserves it quotes 999,998 less. In 4,000 seeded cases the 0.2.85 fee was one unit higher in 1,963 and never lower.
3. **2026-11-25**: upstream SDK commit `44d856a`, whose `package.json` declares `0.2.87-alpha`, rounds the combined fee once and splits it, as the program does.
4. **2026-11-26** (uncommitted working tree): the docs pin moved to `0.2.87-alpha` and the warnings were removed. The SDK create-pool record lists those edits.

The program side of this entry is unchanged throughout.""",
        evidence="Program and both SDK revisions source-inspected; 0.2.85 rounding numerically reproduced. The published `0.2.87-alpha` tarball was not compared with `44d856a` in this audit.",
        not_available="No byte-identity check for `0.2.87-alpha`. SDK not executed.",
        status="Program side pending Raydium smart-contract engineering review; SDK mismatch resolved upstream in 0.2.87-alpha (source-inspected)",
        sections=[
            S("algorithms/slippage-and-price-impact", "## Sizing `minAmountOut` and `maxAmountIn`", base="183e81c5", label="before the 2026-11-21 SDK warning"),
            S("algorithms/slippage-and-price-impact", "## Sizing `minAmountOut` and `maxAmountIn`", base="68f5fdaf", label="2026-11-21 one-unit claim"),
            S("algorithms/slippage-and-price-impact", "## Sizing `minAmountOut` and `maxAmountIn`", base="5c612ee0", label="committed 2026-11-22/23 wording, 0.2.85-alpha"),
        ],
    ),
    dict(
        id="MATH-CPMM-008",
        title="SDK `computeSwapAmount` creator-fee side and disabled-pool rate",
        product="CPMM (SDK)",
        record="cpmm-docs-updates#quotes-and-slippage",
        pages="[Code demos, Swap (base-input)](/docs/en/products/cpmm/code-demos#swap-base-input) · [Swap from CLI, The script](/docs/en/quick-start/swap-from-cli#the-script)",
        classification="SDK quote behaviour (economic result of a quote); superseded by an upstream SDK fix",
        sources=f"[pool.rs L278–286, L343–349]({CP}/states/pool.rs#L278-L349) · [SDK 0.2.85 cpmm.ts L1600–1621]({SDK}/raydium/cpmm/cpmm.ts#L1600-L1621) · [SDK 0.2.87 cpmm.ts L1593–1620]({SDK87}/raydium/cpmm/cpmm.ts#L1593-L1620)",
        units="Base units",
        denominator="`1_000_000`",
        rounding="As MATH-CPMM-007",
        edges="`OnlyTokenA`/`OnlyTokenB` change side with direction; a disabled pool charges no creator fee whatever the tier rate.",
        derivation="""0.2.85-alpha chose the creator-fee side as `BothToken || OnlyTokenB` for every direction and passed the tier's creator rate to every pool. Saved 2026-11-22 evidence (`cpmm-quotes-2026-11-22/`): on a disabled pool `computeSwapAmount` quoted 28,519,682 output units fewer than the program pays; on an `OnlyTokenA` pool it quoted 198,622 more. 0.2.87-alpha (`44d856a`) uses the program's side rule and `enableCreatorFee ? rate : 0`. The docs now call `computeSwapAmount` directly (uncommitted 2026-11-26 edits).""",
        evidence="Both SDK revisions source-inspected in this audit; quote comparison counts are from the saved 2026-11-22 run of `scripts/compare-cpmm-quotes.mjs`, not re-run.",
        not_available="0.2.87-alpha not executed; the quote comparison was not re-run against it.",
        status="SDK mismatch resolved upstream in 0.2.87-alpha (source-inspected); not re-measured",
        sections=[S("quick-start/swap-from-cli", "## The script"), S("quick-start/swap-from-cli", "## What just happened")],
    ),
    dict(
        id="MATH-CPMM-009",
        title="Slippage checks, Token-2022 transfer fees and the exact-output gross-up",
        product="CPMM",
        record="cpmm-docs-updates#quotes-and-slippage",
        pages="[Math, SwapBaseOutput](/docs/en/products/cpmm/math#swapbaseoutput-output-exact) · [Fees, Interaction with Token-2022 transfer fees](/docs/en/products/cpmm/fees#interaction-with-token-2022-transfer-fees)",
        classification="Economic semantic correction (what the slippage bound compares); order-of-operations correction",
        sources=f"[swap_base_input.rs L142–156]({CP}/instructions/swap_base_input.rs#L142-L156) · [swap_base_output.rs L23–92]({CP}/instructions/swap_base_output.rs#L23-L92) · [calculator.rs L145–201]({CP}/curve/calculator.rs#L145-L201)",
        units="Base units",
        denominator="`1_000_000`; Token-2022 transfer fee in basis points with a maximum",
        rounding="Exact output: output-side creator gross-up `ceil(out × 1e6 / (1e6 − rate))`, curve input `ceil`, fee gross-up `ceil`",
        edges="Exact input: `amount_received = out − output transfer fee` must be `≥ minimum_amount_out`. Exact output: the output transfer fee is added first, then the creator gross-up, then the curve inverts.",
        derivation="""Vector: 1,000,000 out with a 0.05% output-side creator fee needs a gross output of `ceil(1,000,500.25) = 1,000,501` before the curve. The SDK quote helpers apply no transfer fee, so a quote on a transfer-fee mint overstates what arrives.""",
        evidence="Source-inspected; gross-up reproduced.",
        not_available="Transfer-fee mints not exercised.",
        status=PENDING,
        sections=[S("products/cpmm/math", "## SwapBaseOutput (output-exact)"), S("products/cpmm/fees", "## Interaction with Token-2022 transfer fees")],
    ),
    dict(
        id="MATH-CPMM-010",
        title="Initial LP, the 100-unit lock and the `lp_supply` gap",
        product="CPMM",
        record="cpmm-docs-updates#lp-supply-and-pool-creation",
        pages="[Instructions, `Initialize`](/docs/en/products/cpmm/instructions#initialize) · [Accounts, `PoolState`](/docs/en/products/cpmm/accounts#poolstate)",
        classification="Confirmed defect in an invariant statement; formula correction (vault balances after transfer fees)",
        sources=f"[initialize.rs L352–395]({CP}/instructions/initialize.rs#L352-L395) · [pool.rs L105–106]({CP}/states/pool.rs#L105-L106) · `pool-lp-supply.csv`",
        units="LP base units (9 decimals)",
        denominator="None",
        rounding="`liquidity = integer_sqrt(vault_0 × vault_1)` floors; mint `liquidity − 100`",
        edges="`liquidity < 100` fails with `InitLpAmountTooLess`; `liquidity = 100` mints 0. The 100 units are counted in `lp_supply` but never minted; this is an intentional lock, separate from rounding dust. Direct burns through the token program widen the gap, which `lp_supply` never sees.",
        derivation="""Vectors: vaults 10⁹ / 2·10⁹ mint 1,414,213,462; 10,000 / 1 mint 0; 99 / 101 fail. Withdrawals divide by `lp_supply`, which includes the locked 100, so the pool can never be emptied. The 226-of-615 count of pools with a gap above 100 is a 2026-11-21 observation.""",
        evidence="Source-inspected; numerically reproduced; gap count from saved evidence.",
        not_available="Gap count not re-observed.",
        status=PENDING,
        sections=[S("products/cpmm/instructions", "## `Initialize`")],
    ),
    dict(
        id="MATH-CPMM-011",
        title="Precision rules, deposit ceiling and SDK slippage on deposits and withdrawals",
        product="CPMM",
        record="cpmm-docs-updates#swap-deposit-and-withdraw-details",
        pages="[Math, Precision and overflow](/docs/en/products/cpmm/math#precision-and-overflow) · [Code demos, Deposit liquidity](/docs/en/products/cpmm/code-demos#deposit-liquidity) · [Code demos, Withdraw liquidity](/docs/en/products/cpmm/code-demos#withdraw-liquidity)",
        classification="Integer-rounding correction; SDK behaviour correction",
        sources=f"[constant_product.rs L36–70]({CP}/curve/constant_product.rs#L36-L70) · [withdraw.rs L112–180]({CP}/instructions/withdraw.rs#L112-L180) · [SDK cpmm.ts L526, L616–654]({SDK}/raydium/cpmm/cpmm.ts#L526-L654)",
        units="Base units",
        denominator="LP supply",
        rounding="Deposit amounts `ceil`, but only when the floor is above zero; withdrawal amounts `floor`",
        edges="A deposit side whose floor is 0 stays 0, and then fails with `ZeroTradingTokens`. The SDK lowers the requested LP by `slippage` on deposit and sets each withdrawal minimum to `(1 − slippage)` of the pro-rata share.",
        derivation="""Vector: 1 LP of 10⁹ against vaults 3·10⁹ / 10⁸ asks for 3 and 0, not 3 and 1.""",
        evidence="Source-inspected; deposit edge reproduced.",
        not_available="SDK not executed.",
        status=PENDING,
        sections=[S("products/cpmm/math", "## Precision and overflow"), S("products/cpmm/code-demos", "## Deposit liquidity"), S("products/cpmm/code-demos", "## Withdraw liquidity")],
    ),
    dict(
        id="MATH-CPMM-012",
        title="Observation update rule",
        product="CPMM",
        record="cpmm-docs-updates#the-price-oracle",
        pages="[Math, Observation update rule](/docs/en/products/cpmm/math#observation-update-rule) · [Accounts, Observation](/docs/en/products/cpmm/accounts#observation)",
        classification="Confirmed defect in the old formula and timing rule",
        sources=f"[oracle.rs L11, L78–141]({CP}/states/oracle.rs#L11-L141) · [pool.rs L248–254]({CP}/states/pool.rs#L248-L254)",
        units="Q32.32 prices; seconds",
        denominator="`2^32`",
        rounding="`floor(y · 2^32 / x)`; cumulatives wrap modulo `2^128`",
        edges="Entries are at least 15 seconds apart; a full 100-entry buffer spans at least 1,485 seconds; the first swap only sets the start timestamp.",
        derivation="""Each swap passes the fee-excluded price from **before** it. Between entries the newest entry accumulates in place, so its cumulative can run up to 15 seconds ahead of its own timestamp. A TWAP must subtract with wrapping arithmetic.""",
        evidence="Source-inspected.",
        not_available="No TWAP was computed from live observations.",
        status=PENDING,
        sections=[S("products/cpmm/math", "## Observation update rule"), S("products/cpmm/accounts", "### Observation")],
    ),
    dict(
        id="MATH-CPMM-013",
        title="Creator-fee rate defaults on pages outside the chapter, and the changelog notes",
        product="CPMM",
        record="cpmm-docs-updates#editorial-pass-on-23-november",
        pages="[Fee comparison](/docs/en/reference/fee-comparison) · [Protocol fees](/docs/en/ray/protocol-fees#separate-cpmm-creator-fee) · [FAQ](/docs/en/getting-started/faq#who-receives-cpmm-creator-fees) · [2026-09-19 changelog](/docs/en/reference/changelog/2026-09-19-cpmm-creator-fee-protocol-share) · [2026-10-30 changelog](/docs/en/reference/changelog/2026-10-30-cpmm-initialize-v2)",
        classification="Point-in-time configuration correction; separates protocol defaults from live values",
        sources=f"[lib.rs L97–105]({CP}/lib.rs#L97-L105) · [create_config.rs L32–52]({CP}/instructions/admin/create_config.rs#L32-L52) · `amm-configs.csv` (2026-11-21)",
        units="Millionths",
        denominator="`1_000_000`",
        rounding="Not applicable",
        edges="The share rate starts at 0 on a new config; the creator-fee rate has no default and is an argument.",
        derivation="""Three pages said the creator-fee rate is zero by default. All 25 tiers read on 2026-11-21 had a non-zero rate. The changelog entries keep their dated text with a dated note on top.""",
        evidence="Source-inspected; saved config reads.",
        not_available="Not re-observed.",
        status=OBSERVED,
        sections=[S("ray/protocol-fees", "## Separate CPMM creator fee"), S("getting-started/faq", "### Who receives CPMM creator fees?")],
    ),
    dict(
        id="MATH-CPMM-014",
        title="`CreateAmmConfig` rate bounds",
        product="CPMM",
        record="cpmm-docs-updates#swap-deposit-and-withdraw-details",
        pages="[Instructions, `CreateAmmConfig`](/docs/en/products/cpmm/instructions#createammconfig)",
        classification="Constraint correction",
        sources=f"[lib.rs L105–109]({CP}/lib.rs#L105-L109) · [update_config.rs]({CP}/instructions/admin/update_config.rs)",
        units="Millionths",
        denominator="`1_000_000`",
        rounding="Not applicable",
        edges="`trade_fee_rate + creator_fee_rate < 1_000_000`, plus single-rate caps enforced with `assert!` (a panic, not a named error).",
        derivation="""The old page gave only `protocol_fee_rate + fund_fee_rate ≤ 1_000_000`. The bound that keeps `calculate_pre_fee_amount` finite is the strict `trade + creator < 1_000_000`, because the gross-up divides by `1_000_000 − (trade + creator)`.""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/cpmm/instructions", "## `CreateAmmConfig`")],
    ),
    dict(
        id="MATH-CPMM-015",
        title="Priority-fee arithmetic on the fee comparison",
        product="Network fees",
        record="cpmm-docs-updates#compute-figures-on-other-pages",
        pages="[Fee comparison, Network fees per typical operation](/docs/en/reference/fee-comparison#network-fees-per-typical-operation)",
        classification="Worked-example arithmetic correction (follows the CU figure change)",
        sources="Solana compute-budget pricing: `ceil(compute_unit_price × compute_unit_limit / 1_000_000)` lamports",
        units="Lamports; micro-lamports per CU",
        denominator="`1_000_000`",
        rounding="`ceil`",
        edges="None.",
        derivation="""At 10,000 µLamports/CU a 25,000-CU transaction pays 250 lamports. The priority fee equals the 5,000-lamport base fee at 200,000 µLamports/CU.""",
        evidence="Arithmetic reproduced. The CU medians are the saved 2026-11-20 sample.",
        not_available="CU figures not re-measured.",
        status=ARITH,
        sections=[S("reference/fee-comparison", "## Network fees per typical operation")],
    ),
    # ------------------------------------------------------------------ CLMM
    dict(
        id="MATH-CLMM-001",
        title="Live fee tiers, their split and the tick-spacing price steps",
        product="CLMM",
        record="clmm-docs-updates#the-live-fee-tiers",
        pages="[Fees, Fee tiers](/docs/en/products/clmm/fees#fee-tiers) · [Ticks and positions, Tick spacing](/docs/en/products/clmm/ticks-and-positions#tick-spacing)",
        classification="Point-in-time configuration correction; table arithmetic",
        sources="`amm-configs.csv`, `pools.csv` in `public/tino-changes/evidence/clmm-2026-11-22/`",
        units="Millionths; price ratio per tick `1.0001`",
        denominator="`1_000_000`",
        rounding="Price steps shown to two decimals",
        edges="Index is not ordered by fee; spacing belongs to the tier, not the rate.",
        derivation="""On 2026-11-22: index 0 is 0.01% at spacing 10, index 1 is 0.25%, index 2 is 0.05%; every tier sends 12% to protocol and 4% to fund. Price steps `1.0001^s − 1`: 0.01%, 0.10%, 0.60%, 1.21% for spacings 1, 10, 60, 120.""",
        evidence="Arithmetic reproduced; tier values from saved reads (multiple RPC reads, not one common slot).",
        not_available="Not re-observed.",
        status=OBSERVED,
        sections=[S("products/clmm/fees", "## Fee tiers"), S("products/clmm/ticks-and-positions", "## Tick spacing")],
    ),
    dict(
        id="MATH-CLMM-002",
        title="Step fee: input and output side, exact input and output, partial and full steps",
        product="CLMM",
        record="clmm-docs-updates#which-side-pays-the-fee-and-how-much",
        pages="[Math, Fees on each step](/docs/en/products/clmm/math#fees-on-each-step) · [Math, Single-tick swap step](/docs/en/products/clmm/math#single-tick-swap-step) · [Math, Worked example](/docs/en/products/clmm/math#worked-example-exact-input-swap)",
        classification="Confirmed mathematical defect in the old text (one formula for every case); exact-output branches and a liquidity-notation error in the worked example corrected during this audit",
        sources=f"[swap_math.rs L31–212]({CL}/libraries/swap_math.rs#L31-L212) · [pool_fee.rs L258–276]({CL}/states/pool_fee.rs#L258-L276) · [liquidity_math.rs `get_delta_amounts_for_swap`]({CL}/libraries/liquidity_math.rs) · [sqrt_price_math.rs]({CL}/libraries/sqrt_price_math.rs)",
        units="Token base units; sqrt prices Q64.64; liquidity a plain `u128`",
        denominator="`FEE_RATE_DENOMINATOR_VALUE = 1_000_000`; `fee_rate` includes any dynamic surcharge",
        rounding="Exact input, fee on input: price input `floor(rem × (1e6 − f) / 1e6)`; partial step `fee = rem − amount_in`; full step `ceil(amount_in × f / (1e6 − f))`. Fee on output: `ceil(gross × f / 1e6)`. Exact output, fee on input: `ceil(amount_in × f / (1e6 − f))`. Exact output, fee on output: target `ceil(rem × 1e6 / (1e6 − f))`, fee capped so net equals the request. Amounts in round up, amounts out round down",
        edges="Exact input with the fee on the output, on a partial step, charges the whole remainder as input. A step whose input cannot move the price by one Q64 unit charges the whole remainder as fee and outputs nothing.",
        derivation="""The 2026-11-22 correction gave the exact-input branches. This audit added the exact-output branches and the fee-on-output partial-step rule from the same function. Vectors with an exact-integer port of `compute_swap`: the worked example (L = 1,000,000, 1,000 token0 in, fee 500) gives amount_in 999, fee 1, out 998, and 3,005 token0 (rounded up) to reach tick −60. The page stated `L = 1_000_000 × 2^64`; with that liquidity the same step cannot move the price and charges all 1,000 as fee with zero output, so this audit corrected the stated `L`. A full step at 0.25% with `amount_in` 349,838,562 has fee 876,789.""",
        evidence="Source-inspected; numerically reproduced with ports of `compute_swap`, `get_delta_amounts_for_swap`, the next-sqrt-price helpers and `get_sqrt_price_at_tick`.",
        not_available="SDK swap simulator not run. No on-chain simulation.",
        status=PENDING,
        sections=[S("products/clmm/math", "## Fees on each step"), S("products/clmm/math", "## Worked example: exact-input swap")],
    ),
    dict(
        id="MATH-CLMM-003",
        title="Fee split, the fee-growth token and fees with no liquidity in range",
        product="CLMM",
        record="clmm-docs-updates#which-side-pays-the-fee-and-how-much",
        pages="[Fees, Why fees are per-side](/docs/en/products/clmm/fees#why-fees-are-per-side) · [Fees, Per-swap fee split](/docs/en/products/clmm/fees#per-swap-fee-split)",
        classification="Fee-accounting semantic correction",
        sources=f"[swap.rs L189–298]({CL}/instructions/swap.rs#L189-L298) (`apply_swap_amounts`, `spilt_fees`) · [pool_fee.rs `is_fee_on_token0`]({CL}/states/pool_fee.rs#L258-L276)",
        units="Fee-side token base units; fee growth Q64.64 per unit of liquidity",
        denominator="`1_000_000`",
        rounding="Protocol and fund `floor`; LP remainder; `Δfee_growth = floor(lp × 2^64 / L)`, wrapping add",
        edges="With `liquidity = 0` the LP portion is added to the protocol counter. `Token0Only` / `Token1Only` pools accrue fee growth in the configured token in both directions.",
        derivation="""Vectors: a 1,001-unit fee splits 120 / 40 / 841; with no active liquidity the protocol takes 961. On 2026-11-22, 707 of the 2,000 highest-TVL pools were `Token0Only` and 271 `Token1Only` (dated observation).""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="Pool counts not re-observed.",
        status=PENDING,
        sections=[S("products/clmm/fees", "## Why fees are per-side"), S("products/clmm/fees", "## Per-swap fee split")],
    ),
    dict(
        id="MATH-CLMM-004",
        title="Limit orders fill before the tick is crossed, and pay the swap fee",
        product="CLMM",
        record="clmm-docs-updates#limit-orders",
        pages="[Math, Interaction with the LP curve](/docs/en/products/clmm/math#interaction-with-the-lp-curve)",
        classification="Confirmed defect in the old text (fee-free claim and ordering); fee-accounting correction",
        sources=f"[swap.rs L672–790]({CL}/instructions/swap.rs#L672-L790) · [tick_array.rs L508–656]({CL}/states/tick_array.rs#L508-L656)",
        units="Base units; tick price Q64.64",
        denominator="`1_000_000`",
        rounding="Order output `floor`; input to consume an order `ceil`; `amm_fee_amount` `ceil` on the gross input, or `ceil(amount_in × f / (1e6 − f))` when the orders run out",
        edges="FIFO: the partly filled cohort is consumed first, then the next cohort's phase increments. With the fee on the output, the fee is taken after the order consumption is computed on gross output.",
        derivation="""The swap moves along the curve to tick `t`, fills orders at `t`, and only then crosses `t`. The fee on the order portion goes through the same `apply_swap_amounts` split as a curve step.""",
        evidence="Source-inspected.",
        not_available="No numeric limit-order fill was simulated beyond settlement (MATH-CLMM-006).",
        status=PENDING,
        sections=[S("products/clmm/math", "### Interaction with the LP curve")],
    ),
    dict(
        id="MATH-CLMM-005",
        title="Dynamic-fee parameter ranges and the live configs",
        product="CLMM",
        record="clmm-docs-updates#dynamic-fee",
        pages="[Fees, Choosing parameters](/docs/en/products/clmm/fees#choosing-parameters) · [Instructions, `CreateDynamicFeeConfig`](/docs/en/products/clmm/instructions#createdynamicfeeconfig-admin)",
        classification="Point-in-time configuration correction; constraint correction (open upper bounds)",
        sources=f"[pool_fee.rs L75–100]({CL}/states/pool_fee.rs#L75-L100) (`validate_params`) · `dynamic-fee-configs.csv` (2026-11-22)",
        units="Seconds; `reduction_factor` of 10,000; `dynamic_fee_control` of 100,000",
        denominator="10,000 and 100,000",
        rounding="Not applicable",
        edges="`reduction_factor` in 1..9,999; `dynamic_fee_control` in 1..99,999; `decay_period > filter_period > 0`; `max_volatility_accumulator × tick_spacing ≤ u32::MAX`.",
        derivation="""The "pilot pool" ranges described no live config. The four on-chain configs on 2026-11-22 had filter periods 10–30 s and `dynamic_fee_control` 1,736–99,999; 213 of the 2,000 highest-TVL pools used a dynamic fee. The API disagreed with the accounts on 14 of 20 calibration fields.""",
        evidence="Source-inspected; values from saved reads.",
        not_available="Not re-observed.",
        status=OBSERVED,
        sections=[S("products/clmm/fees", "### Choosing parameters"), S("products/clmm/instructions", "## `CreateDynamicFeeConfig` (admin)")],
    ),
    dict(
        id="MATH-CLMM-006",
        title="Limit-order settlement",
        product="CLMM",
        record="clmm-docs-updates#limit-orders",
        pages="[Math, Matching step](/docs/en/products/clmm/math#matching-step)",
        classification="Confirmed defect in the old formula; integer-rounding rule made explicit",
        sources=f"[limit_order.rs L78–232]({CL}/states/limit_order.rs#L78-L232)",
        units="Order input-token base units; ratios Q64.64",
        denominator="`unfilled_ratio_x64`",
        rounding="`ideal_remaining = floor(settle_base × tick_ratio / order_ratio)`; one unit held back when the division is inexact; output `floor`",
        edges="The held-back unit is not lost: a later full settle pays `output(settle_base) − settled_output`. `filled_amount` uses `ideal_remaining` without the deduction. `total_filled = 0` pays nothing.",
        derivation="""Vectors: `settle_base` 1,000 with the tick ratio a third of the order's (inexact) leaves 333 and pays on 666; with exactly half it leaves 500 and pays on 500.""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="No multi-order cohort simulated.",
        status=PENDING,
        sections=[S("products/clmm/math", "### Matching step")],
    ),
    dict(
        id="MATH-CLMM-007",
        title="Dynamic fee: surcharge, reference update and tick-spacing index",
        product="CLMM",
        record="clmm-docs-updates#dynamic-fee",
        pages="[Math, Dynamic fee derivation](/docs/en/products/clmm/math#dynamic-fee-derivation) · [Math, Accumulator update](/docs/en/products/clmm/math#accumulator-update)",
        classification="Confirmed defect in the old boundaries; integer-rounding rules made explicit (decay floor added during this audit)",
        sources=f"[pool_fee.rs L102–160]({CL}/states/pool_fee.rs#L102-L160) · [swap.rs L456–497]({CL}/instructions/swap.rs#L456-L497) · [pool_fee.rs `tick_spacing_index_from_tick`]({CL}/states/pool_fee.rs#L278-L287)",
        units="`volatility_accumulator` scaled by 10,000; fee in millionths",
        denominator="`100_000 × 10_000 × 10_000`",
        rounding="Surcharge `ceil(dfc × (va × ts)² / 10^13)`, clamped at 100,000, and the total clamped again; decay `floor(va × rf / 10_000)`; tick-spacing index is floor division",
        edges="`Δt < filter_period`: no change. `filter_period ≤ Δt < decay_period`: decay and reset the reference tick and timestamp. `Δt ≥ decay_period`: reference 0. The reference updates once per swap, before the first step.",
        derivation="""Vectors with on-chain config index 3 (`dfc` 1,736): `va` 10,000 at spacing 60 gives 63 (`ceil(62.496)`), 200,000 gives 24,999, and 35,000 at spacing 1 rounds 0.21 up to 1. Boundaries at filter 30 / decay 900: Δt 29 none, 30 and 31 decay, 899 decay, 900 and 901 reset. Decay of 123,457 at 5,000 floors to 61,728. Tick-spacing index at spacing 60: −1 → −1, −60 → −1, −61 → −2, −121 → −3, 59 → 0. The page showed the decay as a real-number product; this audit added the floor.""",
        evidence="Source-inspected; numerically reproduced.",
        not_available="No pool's live accumulator was read.",
        status=PENDING,
        sections=[S("products/clmm/math", "## Dynamic fee derivation"), S("products/clmm/math", "### Accumulator update")],
    ),
    dict(
        id="MATH-CLMM-008",
        title="Out-of-range positions earn no rewards; unemitted rewards",
        product="CLMM",
        record="clmm-docs-updates#tick-arrays-and-positions",
        pages="[Ticks and positions, In-range vs out-of-range](/docs/en/products/clmm/ticks-and-positions#%E2%80%9Din-range%E2%80%9D-vs-%E2%80%9Cout-of-range%E2%80%9D) · [Math, Rewards](/docs/en/products/clmm/math#rewards) · [Fees, Reward streams](/docs/en/products/clmm/fees#reward-streams)",
        classification="Economic semantic correction",
        sources=f"[pool.rs L346–412]({CL}/states/pool.rs#L346-L412)",
        units="Reward growth Q64.64 per unit of liquidity",
        denominator="Active liquidity",
        rounding="`floor`",
        edges="With no liquidity in range, emissions are not credited to anyone; after `end_time` the stream's `authority` can recover the remainder with `CollectRemainingRewards`.",
        derivation="""Reward growth uses the same inside/outside accumulators as fees, so only in-range liquidity accrues it. There is no "emit to out-of-range liquidity" mode.""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/clmm/ticks-and-positions", '## "In-range" vs "out-of-range"')],
    ),
    dict(
        id="MATH-CLMM-009",
        title="Position cost does not depend on width",
        product="CLMM",
        record="clmm-docs-updates#tick-arrays-and-positions",
        pages="[Overview, What CLMM is not](/docs/en/products/clmm/overview#what-clmm-is-not) · [Ticks and positions, Tick arrays](/docs/en/products/clmm/ticks-and-positions#tick-arrays)",
        classification="Economic (rent) semantic correction",
        sources=f"[open_position.rs]({CL}/instructions/open_position.rs) · [increase_liquidity_v2.rs L31–36]({CL}/instructions/increase_liquidity_v2.rs#L31-L36)",
        units="Accounts (rent)",
        denominator="None",
        rounding="None",
        edges="Only opening a position or a limit order creates tick arrays; swaps skip uninitialised arrays.",
        derivation="""A position creates at most the two arrays holding its endpoints. Ticks between them are never initialised by the position, so a wide range costs no more rent than a narrow one.""",
        evidence="Source-inspected.",
        not_available="Rent not measured.",
        status=PENDING,
        sections=[S("products/clmm/ticks-and-positions", "### When an array is created")],
    ),
    dict(
        id="MATH-CLMM-010",
        title="Default bitmap coverage",
        product="CLMM",
        record="clmm-docs-updates#tick-arrays-and-positions",
        pages="[Accounts, `TickArrayBitmapExtension`](/docs/en/products/clmm/accounts#tickarraybitmapextension)",
        classification="Arithmetic correction",
        sources=f"[create_pool.rs L84–93]({CL}/instructions/create_pool.rs#L84-L93) · [tick_math.rs `MAX_TICK`]({CL}/libraries/tick_math.rs)",
        units="Ticks",
        denominator="None",
        rounding="None",
        edges="Every pool gets the extension at creation, so the count is always 1.",
        derivation="""512 arrays of 60 ticks on each side reach `MAX_TICK = 443,636` when `512 × 60 × s ≥ 443,636`, that is `s ≥ 15` (460,800); at 14 they reach 430,080.""",
        evidence="Arithmetic reproduced; constants source-inspected.",
        not_available="None.",
        status=ARITH,
        sections=[S("products/clmm/accounts", "### `TickArrayBitmapExtension`")],
    ),
    dict(
        id="MATH-CLMM-011",
        title="Protocol and fund collection move `min(requested, accrued)`",
        product="CLMM",
        record="clmm-docs-updates#rewards-and-fee-collection",
        pages="[Instructions, `CollectProtocolFee` / `CollectFundFee`](/docs/en/products/clmm/instructions#collectprotocolfee-/-collectfundfee) · [Fees, Admin collection](/docs/en/products/clmm/fees#admin-collection)",
        classification="Fee-accounting semantic correction (mixed entry: signer changes stay on the CLMM record)",
        sources=f"[collect_protocol_fee.rs L75–80]({CL}/instructions/admin/collect_protocol_fee.rs#L75-L80)",
        units="Base units",
        denominator="None",
        rounding="None",
        edges="Counters fall by the amount moved; they are not zeroed.",
        derivation="""Same shape as CPMM (MATH-CPMM-003).""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/clmm/fees", "## Admin collection")],
    ),
    dict(
        id="MATH-CLMM-012",
        title="A swap that reaches its price limit fills partly",
        product="CLMM",
        record="clmm-docs-updates#pool-creation-swaps-and-the-router",
        pages="[Math, Numerical robustness](/docs/en/products/clmm/math#numerical-robustness)",
        classification="Edge-condition correction",
        sources=f"[swap.rs L512–526]({CL}/instructions/swap.rs#L512-L526)",
        units="Q64.64 sqrt price",
        denominator="None",
        rounding="None",
        edges="`SqrtPriceLimitOverflow` only for a limit on the wrong side of the current price or outside the price bounds.",
        derivation="""The loop runs until the amount is used up or the price reaches `sqrt_price_limit_x64`, and stops there. A partial fill is a normal outcome, so slippage bounds must be checked against the amount actually swapped.""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/clmm/math", "## Numerical robustness")],
    ),
    dict(
        id="MATH-CLMM-013",
        title="CLMM charges no pool-creation fee",
        product="CLMM",
        record="clmm-docs-updates#code-examples",
        pages="[Code demos, Create a CLMM pool](/docs/en/products/clmm/code-demos#create-a-clmm-pool)",
        classification="Economic semantic correction",
        sources=f"[create_pool.rs]({CL}/instructions/create_pool.rs)",
        units="Lamports",
        denominator="None",
        rounding="None",
        edges="Rent for the new accounts is still paid.",
        derivation="""The old demo said the creator pays a pool-creation fee defined by `AmmConfig`; CLMM's `AmmConfig` has no such field and `CreatePool` transfers none.""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("products/clmm/code-demos", "## Create a CLMM pool")],
    ),
    # ------------------------------------------------------------------ User flows
    dict(
        id="MATH-UFLOW-001",
        title="LP shares of volume: CPMM 0.21% and AMM v4 0.22%",
        product="CPMM, AMM v4 (user flows)",
        record="user-flow-docs-updates#amm-v4-and-pool-selection-corrections",
        pages="[Pool creation, fee configuration](/docs/en/user-flows/choosing-a-pool-type#3-which-fee-configuration-does-the-pool-use) · [Migrate AMM v4 to CPMM](/docs/en/user-flows/migrate-amm-v4-to-cpmm#why-migrate)",
        classification="Unsupported economic claim removed (\"better LP fee split\"); point-in-time UI tier list",
        sources="`AmmConfig` index 0 (CPMM) and AMM v4 defaults; [CPMM config API](https://api-v3.raydium.io/main/cpmm-config), saved in `user-flows-2026-11-22/`",
        units="Fractions of volume",
        denominator="`1_000_000` (CPMM); `25 / 10_000` and `12 / 100` (AMM v4)",
        rounding="CPMM protocol and fund floor, so the LP share is at least 84%",
        edges="The AMM v4 figure is a first-order economic equivalent (MATH-AMMV4-002); a CPMM creator fee, when enabled, is charged on top.",
        derivation="""`0.25% × (1 − 12% − 4%) = 0.21%`; `0.25% × 88% = 0.22%`. CPMM's standard split gives LPs less than AMM v4's default equivalent, so "CPMM offers a better LP fee split by default" was false.""",
        evidence="Arithmetic reproduced.",
        not_available="UI tier list not re-observed.",
        status=ARITH,
        sections=[S("user-flows/choosing-a-pool-type", "### 3. What fee tier matches my pair's volatility?", "### 3. Which fee configuration does the pool use?"), S("user-flows/migrate-amm-v4-to-cpmm", "## Why migrate")],
    ),
    dict(
        id="MATH-UFLOW-002",
        title="Worked fee-APR example",
        product="CPMM, AMM v4 (user flows)",
        record="user-flow-docs-updates#amm-v4-and-pool-selection-corrections",
        pages="[Pool creation, Worked fee-APR example](/docs/en/user-flows/choosing-a-pool-type#worked-fee-apr-example)",
        classification="Worked-example arithmetic correction; unsupported return figures removed",
        sources="The page's stated assumptions",
        units="USD; simple annualised rate",
        denominator="365 / 30",
        rounding="Shown to three decimals of a percent",
        edges="Constant volume and TVL, no compounding, no price change, no creator fee.",
        derivation="""Inputs checked separately from the APR step: `$150M × 0.25% × 84% × ($10k / $50M) = $63` and `$150M × 0.22% × ($10k / $30M) = $110`. Then `63 / 10,000 × 365 / 30 = 0.07665` exactly (1,533 / 20,000) and `110 / 10,000 × 365 / 30 = 803 / 6,000 = 13.38333…%`, shown as 13.383%. The old ~27%, ~18%, ~110% and ~180% did not follow from any stated input. The $63 and $110 are consequences of the assumed volume and TVL, not observed revenue.""",
        evidence="Arithmetic reproduced with exact rationals.",
        not_available="No live volume or TVL used; the example is not a forecast.",
        status=ARITH,
        sections=[S("user-flows/choosing-a-pool-type", "## Worked example: SOL/USDC as an LP", "## Worked fee-APR example")],
    ),
    dict(
        id="MATH-UFLOW-003",
        title="The universal CLMM return multiplier is removed",
        product="CLMM (user flows)",
        record="user-flow-docs-updates#amm-v4-and-pool-selection-corrections",
        pages="[Pool creation](/docs/en/user-flows/choosing-a-pool-type#1-do-you-want-to-manage-a-price-range)",
        classification="Unsupported empirical and economic claim removed",
        sources="None; the old claim cited an unpublished \"top-100 … April 2026\" dataset",
        units="Not applicable",
        denominator="Not applicable",
        rounding="Not applicable",
        edges="Concentrated-liquidity returns depend on range, time in range, active liquidity, price path, volume and fee tier.",
        derivation=""""CLMM's fee capture per dollar is 4–40× higher than CPMM" had no reproducible dataset or method. It is removed rather than corrected; `algorithms/clmm-apr` gives the inputs a reader needs.""",
        evidence="Searched the repository and evidence folders; no dataset found.",
        not_available="The cited dataset.",
        status="Claim removed; no replacement figure",
        sections=[S("user-flows/choosing-a-pool-type", "### 1. Am I willing to rebalance?", "### 1. Do you want to manage a price range?")],
    ),
    dict(
        id="MATH-UFLOW-004",
        title="CPMM withdrawal rounding, the 100-unit lock and transfer fees",
        product="CPMM (user flows)",
        record="user-flow-docs-updates#claim-and-lock-mechanics",
        pages="[Add or remove liquidity, Remove liquidity from a CPMM pool](/docs/en/user-flows/add-remove-liquidity#remove-liquidity-from-a-cpmm-pool)",
        classification="Integer-rounding correction; separates an intentional lock from rounding dust",
        sources=f"[initialize.rs L373–395]({CP}/instructions/initialize.rs#L373-L395) · [withdraw.rs L112–130]({CP}/instructions/withdraw.rs#L112-L130)",
        units="Base units",
        denominator="LP supply",
        rounding="Withdrawal `floor`",
        edges="See MATH-CPMM-010 and MATH-CPMM-011.",
        derivation="""Flooring leaves sub-unit remainders in the pool; the 100 locked LP units are a separate, permanent lock; Token-2022 transfer fees are a third, separate deduction.""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("user-flows/add-remove-liquidity", "## Remove liquidity from a CPMM pool")],
    ),
    dict(
        id="MATH-UFLOW-005",
        title="Burn & Earn: partial CPMM locks and the lock denominator",
        product="LP-Lock (user flows)",
        record="user-flow-docs-updates#claim-and-lock-mechanics",
        pages="[Burn & Earn, Supported pool types](/docs/en/user-flows/burn-and-earn#supported-pool-types) · [Burn & Earn, Verifying a lock](/docs/en/user-flows/burn-and-earn#verifying-a-lock)",
        classification="Economic semantic correction (lock fractions); interface-verified only",
        sources=f"[locking-cpi lib.rs L51–56]({CPI}/programs/locking-cpi/src/lib.rs#L51-L56) (`lock_cp_liquidity(lp_amount)`)",
        units="LP base units",
        denominator="Not defined by the interface; the old `burnPercent` had no stated denominator",
        rounding="Unknown (closed source)",
        edges="CLMM locks a whole position NFT. A high locked share in one pool says nothing about other pools or unlocked LP.",
        derivation="""The CPI takes an arbitrary `lp_amount`, so partial CPMM locks are possible. A locked fraction must be computed by the reader from lock records and the pool's LP supply; the page no longer quotes an undefined percentage.""",
        evidence="Interface-verified from the public CPI.",
        not_available="LP-Lock program source is not public; Fee Key payout arithmetic not verified.",
        status=UNREVIEWED_CLOSED,
        sections=[S("user-flows/burn-and-earn", "## Supported pool types")],
    ),
    dict(
        id="MATH-UFLOW-006",
        title="LaunchLab curve pricing: fixed-price and price-responsive curves",
        product="LaunchLab (user flows)",
        record="user-flow-docs-updates#launchlab-lifecycle-and-buyer-safety",
        pages="[Buying a LaunchLab token, Understand the curve mechanics](/docs/en/user-flows/buying-a-launchlab-token#understand-the-curve-mechanics)",
        classification="Economic semantic correction; SDK-verified only",
        sources=f"[SDK fixedPriceCurve.ts L33–42]({SDK}/raydium/launchpad/curve/fixedPriceCurve.ts#L33-L42)",
        units="Quote per base",
        denominator="Not applicable",
        rounding="Not checked",
        edges="Fixed-price curves keep the price constant; other curves move with each trade.",
        derivation=""""Every buy moves the price up" is false for fixed-price launches. The statement now depends on curve type.""",
        evidence="SDK source-inspected.",
        not_available="LaunchLab program source is not public; on-chain curve arithmetic not verified.",
        status=UNREVIEWED_CLOSED,
        sections=[S("user-flows/buying-a-launchlab-token", "### Understand the curve mechanics")],
    ),
    dict(
        id="MATH-UFLOW-007",
        title="LaunchLab referral rate and fee accounting",
        product="LaunchLab (user flows)",
        record="user-flow-docs-updates#creation-fees-referrals-and-platforms",
        pages="[Earn referral fees (LaunchLab)](/docs/en/user-flows/earn-referral-fees-launchlab#what-you-earn)",
        classification="Point-in-time UI value correction; fee-model coverage added",
        sources="`ui-bundle.json` in `public/tino-changes/evidence/user-flows-2026-11-22/` (`shareFeeRate = 10_000`) · [LaunchLab config API](https://launch-mint-v1.raydium.io/main/configs) (1% maximum share fee)",
        units="Fraction of the applicable trade amount",
        denominator="`1_000_000`",
        rounding="Integer rounding in the closed program, not verified",
        edges="The rate is set per integration up to the config's maximum share fee.",
        derivation="""`10_000 / 1_000_000 = 1%`, not 0.1%. Paid in the quote token within the trade; there is no claim step.""",
        evidence="Arithmetic reproduced; UI bundle saved with its SHA-256 on 2026-11-22.",
        not_available="LaunchLab program source is not public.",
        status=f"{OBSERVED}; {UNREVIEWED_CLOSED.lower()}",
        sections=[S("user-flows/earn-referral-fees-launchlab", "## What you earn")],
    ),
    dict(
        id="MATH-UFLOW-008",
        title="LaunchLab public SOL configuration and UI defaults",
        product="LaunchLab (user flows)",
        record="user-flow-docs-updates#creation-fees-referrals-and-platforms",
        pages="[Creating a LaunchLab token, Configuration options](/docs/en/user-flows/creating-a-launchlab-token#configuration-options) · [Buying a LaunchLab token, Slippage](/docs/en/user-flows/buying-a-launchlab-token#slippage)",
        classification="Point-in-time configuration and UI value correction",
        sources="`user-flows-2026-11-22/` (config API response and UI bundle, saved verbatim)",
        units="SOL; percent",
        denominator="Not applicable",
        rounding="Not applicable",
        edges="Values change with `GlobalConfig` and the UI release.",
        derivation="""Observed on 2026-11-19 and re-captured on 2026-11-22: 85 SOL default raise, 24 SOL minimum, 1% maximum share fee, 80% maximum lock, 15% minimum migration rate, UI presets 100M / 1B / 10B supply, default slippage 2.5%. These are observations, not protocol invariants.""",
        evidence="Saved API and bundle evidence.",
        not_available="Not re-observed in this audit.",
        status=OBSERVED,
        sections=[S("user-flows/buying-a-launchlab-token", "## Slippage")],
    ),
    dict(
        id="MATH-UFLOW-009",
        title="When the LaunchLab vesting clock starts",
        product="LaunchLab (user flows)",
        record="user-flow-docs-updates#launchlab-vesting-clock-start",
        pages="[Creating a LaunchLab token, Vesting](/docs/en/user-flows/creating-a-launchlab-token#vesting) · [Vesting](/docs/en/products/launchlab/vesting) · [Instructions, `Buy`](/docs/en/products/launchlab/instructions#buy-canonical-variant-buyexactin)",
        classification="Timing semantic correction from a transaction sample; interface-verified only; intermediate contradiction preserved",
        sources=f"[raydium_launchpad.json]({IDL}/raydium_launchpad/raydium_launchpad.json) (`PoolState.vesting_schedule.start_time`) · `launchlab-vesting-2026-11-22/result.json`",
        units="Unix seconds",
        denominator="Not applicable",
        rounding="Not applicable",
        edges="The sample is 12 of 102 cliff-locking migrated pools.",
        derivation="""`start_time − cliff_period` is the block time of the instruction that wrote it. Of the 12 sampled pools, the completing buy was found in 10. In 9 its block time equals `start_time − cliff_period`; in 3 of those, migration landed 1 to 9 seconds later, so migration cannot have set it. In the tenth, buy and migration share a slot one second after the inferred time, which fits neither reading. The other 2 had no transaction within 60 seconds in the RPC history. Between the 21 and 22 November passes an uncommitted edit had moved the start to migration; the 22 November pass reverted it on this evidence. This is a sample-based reading, not a source-proven rule.""",
        evidence="Saved mainnet transaction study (`scripts/check-launchlab-vesting.py`).",
        not_available="LaunchLab program source is not public.",
        status=UNREVIEWED_CLOSED,
        sections=[
            S("user-flows/creating-a-launchlab-token", "#### Vesting (optional)", "#### Vesting"),
            S("products/launchlab/vesting", "## Schedule shape", base="98a7fbc0"),
            S("products/launchlab/instructions", "## `Buy` (canonical variant: `BuyExactIn`)", base="98a7fbc0"),
        ],
    ),
    dict(
        id="MATH-UFLOW-013",
        title="Vesting worked example: dates, unlock amounts and rounding",
        product="LaunchLab",
        record="user-flow-docs-updates#launchlab-vesting-clock-start",
        pages="[Vesting, Worked example](/docs/en/products/launchlab/vesting#worked-example) · [Vesting, Linear unlock formula](/docs/en/products/launchlab/vesting#linear-unlock-formula)",
        classification="Unresolved implementation question (rounding direction); worked-example arithmetic checked; caveat added during this audit",
        sources=f"[raydium_launchpad.json]({IDL}/raydium_launchpad/raydium_launchpad.json) (`VestingSchedule`, `VestingRecord`); the SDK computes no unlock amount",
        units="Base units; seconds",
        denominator="`unlock_period`",
        rounding="Not public. The example rounds to the nearest unit",
        edges="`unlock_period = 0` unlocks everything at `start_time`; a claim before `start_time` fails with `VestingNotStarted`.",
        derivation="""The dates hold: 2027-01-01 + 180 days is 2027-06-30, +90 days is 2027-09-28, +270 days is 2028-03-26 (2028 is a leap year). `70_000_000 × 90 / 365 = 17_260_273.97…` and `× 270 / 365 = 51_780_821.92…`. The page showed the nearest values and then treated 17_260_274 as the exact `claimed_amount`. Rounding down would give 17_260_273 and 51_780_821. The second delta, 34_520_548, is the same either way. This audit added that caveat to the page rather than choosing a direction the source does not show.""",
        evidence="Arithmetic reproduced; IDL and SDK inspected.",
        not_available="LaunchLab program source is not public; no claim transaction was decoded.",
        status="Unresolved; " + UNREVIEWED_CLOSED.lower(),
        sections=[S("products/launchlab/vesting", "## Worked example", base="98a7fbc0")],
    ),
    dict(
        id="MATH-UFLOW-010",
        title="CPMM creator-fee accrual in the creator guide",
        product="CPMM (user flows)",
        record="user-flow-docs-updates#creation-fees-referrals-and-platforms",
        pages="[How creator fees work, Phase 2](/docs/en/user-flows/how-creator-fees-work#phase-2-cpmm-creator-fees)",
        classification="Fee-accounting semantic correction",
        sources=f"[collect_creator_fee.rs L101–120]({CP}/instructions/collect_creator_fee.rs#L101-L120) · [collect_creator_fee_permissionless.rs L108–134]({CP}/instructions/collect_creator_fee_permissionless.rs#L108-L134)",
        units="Base units",
        denominator="`1_000_000`",
        rounding="As MATH-CPMM-002",
        edges="Accrual needs a non-zero `creator_fee_rate` and `enable_creator_fee`; `creator_fee_on` decides the token.",
        derivation="""The creator receives the accrued bucket less the protocol share resolved at collection (MATH-CPMM-002).""",
        evidence="Source-inspected.",
        not_available="None.",
        status=PENDING,
        sections=[S("user-flows/how-creator-fees-work", "## Phase 2: CPMM creator fees")],
    ),
    dict(
        id="MATH-UFLOW-011",
        title="Migration economics: ratio remainders and sliced execution",
        product="AMM v4, CPMM (user flows)",
        record="user-flow-docs-updates#amm-v4-and-pool-selection-corrections",
        pages="[Migrate AMM v4 to CPMM, Common concerns](/docs/en/user-flows/migrate-amm-v4-to-cpmm#common-concerns)",
        classification="Unsupported economic claims removed",
        sources="Constant-product deposit math (MATH-AMMV4-007, MATH-CPMM-011)",
        units="Token amounts",
        denominator="Not applicable",
        rounding="Not applicable",
        edges="Two pools at different price ratios cannot both take a withdrawn pair in full.",
        derivation="""A mismatch between the two pools' ratios leaves a possibly large remainder of one token, not dust. Splitting a trade into slices on one constant-product curve does not reduce total price impact by itself, and adds transaction costs.""",
        evidence="Derived from the constant-product formulas.",
        not_available="None.",
        status=ARITH,
        sections=[S("user-flows/migrate-amm-v4-to-cpmm", "### I have a large position. What about slippage?")],
    ),
    dict(
        id="MATH-UFLOW-012",
        title="LaunchLab creation-cost estimates and the sniping claim",
        product="LaunchLab (user flows)",
        record="user-flow-docs-updates#creation-fees-referrals-and-platforms",
        pages="[Creating a LaunchLab token, What creation costs](/docs/en/user-flows/creating-a-launchlab-token#what-creation-costs)",
        classification="Unsupported cost and economic claims removed",
        sources="None retained for the old figures",
        units="SOL",
        denominator="Not applicable",
        rounding="Not applicable",
        edges="Rent, priority fees and platform configuration change the cost.",
        derivation="""The fixed "~0.05–0.1 SOL" and "~0.1–0.5 SOL" estimates had no evidence, and "without an early buy, sniping bots may capture all early tokens at near-zero cost" contradicts a bonding curve that prices every buy. Both are removed; the page tells readers to review the exact balance changes before signing.""",
        evidence="No evidence existed for the removed figures.",
        not_available="No creation transaction was costed.",
        status="Claims removed; no replacement figure",
        sections=[
            S("user-flows/creating-a-launchlab-token", "## What creation costs"),
            S("user-flows/creating-a-launchlab-token", "## JustSendit mode", "## JustSendIt mode"),
            S("user-flows/creating-a-launchlab-token", "## LaunchLab mode", "## Advanced mode"),
            S("user-flows/creating-a-launchlab-token", "## Pitfalls to avoid", "## Operational pitfalls"),
        ],
    ),
]


def git_show(commit: str, path: str) -> str | None:
    r = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True)
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8").replace("\r\n", "\n")


def read_page(path: str) -> str:
    """Read a page from disk without the yellow upstream-diff highlights."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("highlight_upstream_diff", Path(__file__).with_name("highlight-upstream-diff.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.strip(Path(path).read_text(encoding="utf-8").replace("\r\n", "\n"))


def section(text: str | None, heading: str) -> str | None:
    if text is None:
        return None
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.split("\n")
    target = heading.strip()
    for i, line in enumerate(lines):
        if line.strip() == target:
            out = [line]
            for nxt in lines[i + 1 :]:
                m = re.match(r"^(#{1,6})\s", nxt)
                if m and len(m.group(1)) <= level:
                    break
                out.append(nxt)
            return "\n".join(out).rstrip()
    return None


def history(path: str, base: str) -> list[str]:
    r = subprocess.run(["git", "log", "--format=%h %ad %s", "--date=short", f"{base}..HEAD", "--", path], capture_output=True, text=True, encoding="utf-8")
    rows = [l for l in r.stdout.splitlines() if l.strip()]
    d = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", path])
    if d.returncode != 0:
        who = []
        if path in PRE_AUDIT_DIRTY:
            who.append("the uncommitted 2026-11-26 SDK `0.2.87-alpha` follow-up")
        if path in AUDIT_EDITED:
            who.append("this audit (uncommitted, 2026-11-27)")
        rows.insert(0, " and ".join(who) if who else "uncommitted changes of unknown origin")
    return rows


def fence(text: str) -> str:
    return "````text\n" + text + "\n````"


def product_key(entry_id: str) -> str:
    return {"AMMV4": "amm", "CPMM": "cpmm", "CLMM": "clmm", "UFLOW": "uflow"}[entry_id.split("-")[1]]


def render(vectors: dict) -> tuple[str, list[dict]]:
    by_entry: dict[str, list[dict]] = {}
    for v in vectors["vectors"]:
        by_entry.setdefault(v["entry"], []).append(v)
    out: list[str] = []
    manifest: list[dict] = []
    missing: list[str] = []
    for e in ENTRIES:
        base_default = BASE[product_key(e["id"])]
        vs = by_entry.get(e["id"], [])
        passed = sum(1 for v in vs if v["pass"])
        vtext = f"{len(vs)} in `vectors.json`, {passed} pass" if vs else "None; this entry is source-inspected or observational only"
        out.append(f"### {e['id']}\n")
        out.append(f"**{e['title']}**\n")
        rows = [
            ("Product", e["product"]),
            ("Affected pages", e["pages"]),
            ("Classification", e["classification"]),
            ("Recorded in", f"[{RECORD_NAMES[e['record'].split('#')[0]]}](/docs/en/resources/devrel-edits/{e['record']})"),
            ("Pinned source", e["sources"]),
            ("Units and scaling", e["units"]),
            ("Rate denominator", e["denominator"]),
            ("Integer type and rounding", e["rounding"]),
            ("Edge, zero and dust behaviour", e["edges"]),
            ("Evidence executed or read", e["evidence"]),
            ("Evidence not available", e["not_available"]),
            ("Test vectors", vtext),
            ("Status", e["status"]),
        ]
        out.append("| Field | Value |\n|---|---|")
        for k, v in rows:
            assert "|" not in v, (e["id"], k)
            out.append(f"| {k} | {v} |")
        out.append("")
        out.append(f"**Derivation and reasoning.** {e['derivation']}\n")
        hist_lines: list[str] = []
        acc: list[str] = []
        files_seen = set()
        for s_ in e["sections"]:
            path = f"docs/en/{s_['file']}.mdx"
            base = s_["base"] or base_default
            was = section(git_show(base, path), s_["heading"])
            now = section(read_page(path), s_["now_heading"])
            if now is None:
                missing.append(f"{e['id']}: now heading {s_['now_heading']!r} in {path}")
            name = f"`{s_['file']}`, {s_['now_heading'].lstrip('# ').strip()}".replace('"', "'")
            if s_["label"]:
                acc.append(f'<Accordion title="Intermediate ({s_["label"]}): {name.replace(chr(96), "")} at {base}">\n\n{fence(was) if was else "Section absent at " + base + "."}\n\n</Accordion>\n')
                continue
            acc.append(f'<Accordion title="Was: {name.replace(chr(96), "")} at {base}">\n\n{fence(was) if was else "No previous coverage: the section did not exist at " + base + "."}\n\n</Accordion>\n')
            acc.append(f'<Accordion title="Now: {name.replace(chr(96), "")} in the working tree">\n\n{fence(now) if now else "Section not found."}\n\n</Accordion>\n')
            if path not in files_seen:
                files_seen.add(path)
                h = history(path, base)
                hist_lines.append(f"- `{path}` since `{base}`: " + ("; ".join(f"`{x.split(' ', 1)[0]}` {x.split(' ', 1)[1]}" if re.match(r"^[0-9a-f]{7,12} \d{4}-", x) else x for x in h) if h else "no later change"))
        # Sections whose label marks them as intermediate need the current text too.
        labelled = [s_ for s_ in e["sections"] if s_["label"]]
        if labelled:
            s_ = labelled[0]
            path = f"docs/en/{s_['file']}.mdx"
            now = section(read_page(path), s_["now_heading"])
            acc.append(f'<Accordion title="Now: {s_["file"]}, {s_["now_heading"].lstrip("# ").replace(chr(96), "").replace(chr(34), chr(39))} in the working tree">\n\n{fence(now) if now else "Section not found."}\n\n</Accordion>\n')
            h = history(path, labelled[0]["base"])
            hist_lines.append(f"- `{path}` since `{labelled[0]['base']}`: " + "; ".join(f"`{x.split(' ', 1)[0]}` {x.split(' ', 1)[1]}" if re.match(r"^[0-9a-f]{7,12} \d{4}-", x) else x for x in h))
        if acc:
            out.append("**Change history.**\n")
            out.extend(hist_lines)
            out.append("")
            out.append("<AccordionGroup>\n")
            out.extend(acc)
            out.append("</AccordionGroup>\n")
        manifest.append(
            {
                "id": e["id"],
                "title": re.sub(r"`", "", e["title"]),
                "product": e["product"],
                "classification": e["classification"],
                "status": e["status"],
                "files": sorted({f"docs/en/{s_['file']}.mdx" for s_ in e["sections"]}),
                "was_commit": sorted({s_["base"] or base_default for s_ in e["sections"]}),
                "pinned_sources": re.findall(r"\((https://github\.com/[^)]+)\)", e["sources"]),
                "rounding_rule": e["rounding"],
                "edge_conditions": e["edges"],
                "vectors": [{k: v[k] for k in ("vector", "inputs", "expected", "actual", "pass", "rounding_rule")} for v in vs],
                "evidence": e["evidence"],
                "not_available": e["not_available"],
                "evidence_timestamp": "2026-11-27",
            }
        )
    if missing:
        print("missing sections:\n  " + "\n  ".join(missing), file=sys.stderr)
        sys.exit(1)
    return "\n".join(out), manifest


HEADER = """---
title: "Math and fee corrections"
description: "Every mathematical and fee-distribution correction from the AMM v4, CPMM, CLMM and user-flow DevRel passes, with the complete before and after text, the program arithmetic behind it and its review status. None has been approved by Raydium smart-contract engineering."
---

<Warning>
  **Pending engineering review.** These entries document proposed corrections derived from public program source, SDK and interface source, saved evidence and independent arithmetic. They have not been approved by Raydium smart-contract engineering. Treat substantive mathematical and fee-distribution changes as pending independent smart-contract-engineer validation.
</Warning>

- 2026-11-27 · **Math and fee review:** collects the mathematical and economic corrections from the [AMM v4](/docs/en/resources/devrel-edits/amm-v4-docs-updates), [CPMM](/docs/en/resources/devrel-edits/cpmm-docs-updates), [CLMM](/docs/en/resources/devrel-edits/clmm-docs-updates) and [user-flow](/docs/en/resources/devrel-edits/user-flow-docs-updates) records into one page, rechecks each against the program source with exact integer arithmetic, and corrects five statements those passes left inexact or unqualified. No upstream PR has been opened. The changes are in this checkout.

**In short.** Mathematical changes need validation by a smart-contract engineer, because wrong math is more serious than an inconsistent instruction list. This page is the package for that review. Each entry gives the complete affected section as it was before the pass and as it is now, the pinned source lines, the units, denominators and rounding rules, the edge cases and integer test vectors. The other DevRel records keep a one-line summary that links here.

Rechecking found five statements that needed correcting:

- **AMM v4, `k` after PnL settlement** ([MATH-AMMV4-001](#math-ammv4-001)). The Math page said `k` shrinks by `pnl_numerator / pnl_denominator` of its growth. The program takes that fraction of each reserve's growth, which is that fraction of the growth in `√k`. `k` loses slightly more: 12.03% of its growth at 1% growth, 15.52% at 300%. The page now gives the closed form.
- **CLMM, step fee** ([MATH-CLMM-002](#math-clmm-002)). The Math page gave only the exact-input branches. It now has the exact-output branches and the fee-on-output partial-step rule. Its worked example stated `L = 1_000_000 × 2^64` but computed with `L = 1_000_000`. With the stated `L`, the step would charge the whole input as fee and return nothing.
- **CLMM, dynamic-fee decay** ([MATH-CLMM-007](#math-clmm-007)). The decay is rounded down on-chain. The page showed it as a real-number product; it now shows the floor.
- **AMM v4 Glossary** ([MATH-AMMV4-006](#math-ammv4-006)). The PnL entry still described OpenBook-fill profits and a "0.03% protocol-fee path". It now describes growth-based settlement.
- **LaunchLab vesting example** ([MATH-UFLOW-013](#math-uflow-013)). It rounded unlock amounts to the nearest unit and then used them as exact on-chain values. LaunchLab's source is not public, so the rounding direction is unknown; the page now says so.

**How to read this page.** Each entry starts with a field table. **Derivation and reasoning** is the independent check. **Change history** lists every commit that touched the quoted file after the pass began. The accordions quote the whole section: **Was** as it stood at the pass's starting commit, and **Now** as it stands in this working tree. Both are read from git and from disk by `scripts/build-devrel-math-page.py`, never retyped. Some entries also show an **Intermediate** version. The evidence and status fields use these labels:

| Label | Meaning |
|---|---|
| Source-inspected | The pinned program or SDK source was read |
| Numerically reproduced | An exact-integer port of that source was run on the stated vectors |
| Interface-verified | Only an IDL, CPI interface or SDK was available; the program is closed-source |
| Dated mainnet observation | A saved RPC, API or UI read from the stated date; not re-observed here |
| Pending Raydium smart-contract engineering review | No Raydium engineer has reviewed the entry |

## Audit scope and baseline

- **Repository:** the local checkout whose `origin` is `trilltino/raydium-docs-v1-tino`, `upstream` is `raydium-io/raydium-docs-v1`. Branch `main`, `HEAD` `5c612ee0` (2026-11-23).
- **Working tree:** dirty. Before this audit started, 241 tracked files carried uncommitted edits dated 2026-11-26, mainly moving the SDK pin to `0.2.87-alpha`. Those edits also removed the dated 2026-11-23 line from the top of each of the four records. Its CPMM content survives in that record's own section. Its two AMM v4 removals are now recorded in [MATH-AMMV4-002](#math-ammv4-002) and on the AMM v4 record. This audit adds its own edits on top and commits nothing. Untracked before this audit: `deep-research-report.md` and `public/tino-changes/evidence/code-demo-typecheck-2026-11-26/`.
- **Pass commits and the commit each Was quote comes from:**

  | Pass | Commits | Was quotes from |
  |---|---|---|
  | AMM v4, 2026-11-20 (committed 2026-11-21) | `fc35b844`, then `6bbd9f3a`, `1e22cc84`, `560eb409`, `446353c5` | `d6526b64` |
  | User flows, 2026-11-21 and 22 November follow-up | `6bbd9f3a`, `560eb409`, `446353c5` | `c9b105a1` |
  | SDK pool-creation caveats, 2026-11-21 | `7be407cf` | `183e81c5` |
  | CPMM, 2026-11-21 and 22 November follow-up (one commit) | `6351b99e`, `b6e48e67`, `446353c5` | `68f5fdaf` (present locally) |
  | CLMM, 2026-11-22 | `560eb409`, `446353c5` | `98a7fbc0` |
  | Editorial pass, 2026-11-23 | `446353c5`, `5c612ee0` | per pass above |
  | SDK `0.2.87-alpha` follow-up, 2026-11-26 | uncommitted | `5c612ee0` |

- **Program and SDK pins:** `raydium-amm` [`9c54069`](https://github.com/raydium-io/raydium-amm/tree/9c54069c6bd86d52cd6622705b98c274ee33ba4a) (pre-removal history at [`c613c87`](https://github.com/raydium-io/raydium-amm/tree/c613c87c41edbe21112c9b8341774a70009c6d7b)), `raydium-cp-swap` [`3d69122`](https://github.com/raydium-io/raydium-cp-swap/tree/3d69122790e97cd6aff24e8ba95940793773f58c) and `raydium-clmm` [`6d7a0f82`](https://github.com/raydium-io/raydium-clmm/tree/6d7a0f82d2f293c553c69aaf943377367c6c4cc6). On 2026-11-27 all three were still the upstream `HEAD`, so the pinned audit state and current upstream are the same source. The SDK at [`32a184e`](https://github.com/raydium-io/raydium-sdk-V2/tree/32a184eb0aea15ddbb485e24a1a73d3723fd94d6) (`0.2.85-alpha`) is no longer `HEAD`. Upstream [`44d856a`](https://github.com/raydium-io/raydium-sdk-V2/commit/44d856ae7cfd2a25fa3b62724a564502978d7589) (2026-11-25, `package.json` `0.2.87-alpha`) changed the CPMM quote math (MATH-CPMM-007 and -008) and left the AMM v4 liquidity module unchanged (MATH-AMMV4-011).
- **Closed source:** LaunchLab, LP-Lock (Burn & Earn), Farm, AMM Routing and Stable AMM have no public program source. Entries about them are interface-verified at most, and say so.
- **Not established:** that any deployed binary was built from the cited source. No ELF hash or reproducible-build comparison was made.

## How the vectors were run

`scripts/check-devrel-maths.py` ports each formula line for line from the pinned source into Python integers, which have arbitrary precision, so no float enters any program path. Real-number comparisons use exact fractions or 100-digit decimals and are labelled as idealised. It runs @@N@@ vectors, including minimum values, zero and dust, asymmetric decimals in both reserve orientations, large values, the dynamic-fee time boundaries and negative ticks, plus 2,000 seeded random AMM v4 swap histories and 4,000 seeded CPMM rounding cases. All pass. The results are in `public/tino-changes/evidence/devrel-maths-audit-2026-11-27/vectors.json`. `manifest.json` in the same folder lists each entry's files, commits, sources, vectors and limits. Nothing was sent to an RPC, simulated on-chain, signed or submitted.

## Entries
"""

FOOTER = """
## Summary of this audit

- **Confirmed corrections:** every entry above whose status is pending review. Each follows from the pinned source, and its vectors reproduce the page figures.
- **Corrections modified during this audit:** [MATH-AMMV4-001](#math-ammv4-001) (`k` shrinks by more than `α` of its growth; booked amounts restore decimals before flooring), [MATH-AMMV4-003](#math-ammv4-003) and [MATH-AMMV4-005](#math-ammv4-005) (the growth base made explicit), [MATH-AMMV4-006](#math-ammv4-006) (Glossary), [MATH-CLMM-002](#math-clmm-002) (exact-output branches and the worked example's `L`), [MATH-CLMM-007](#math-clmm-007) (decay floor), [MATH-UFLOW-013](#math-uflow-013) (vesting rounding caveat).
- **Unsupported claims removed by the passes:** the "handful of legacy pools" with non-default AMM v4 fees, the "better LP fee split" for CPMM, the 4–40× CLMM multiplier and its dataset, the old APR figures, the LaunchLab cost estimates and the sniping claim. None is restored.
- **Unresolved:** whether the program's rounding of the AMM v4 baseline reset (normalised `delta` versus restored PnL) should be documented as carrying sub-unit growth into the next settlement; the integer arithmetic of LaunchLab, LP-Lock and Farm, which no public source shows; the Stable AMM pages' per-swap `pnl_portion` formula, which no public source shows and this audit did not change; and SDK `0.2.87-alpha`'s published tarball identity.
- **Tests executed:** the @@N@@ vectors and the two seeded randomised checks above, against ports of public source.
- **Tests not executed:** no RPC read, on-chain simulation, SDK run or transaction. The 2026-11-20 to 2026-11-22 mainnet observations were not re-run.

<Warning>
  These entries document proposed corrections derived from public program source, SDK and interface source, saved evidence and independent arithmetic. They have not been approved by Raydium smart-contract engineering. Treat substantive mathematical and fee-distribution changes as pending independent smart-contract-engineer validation.
</Warning>
"""


def main() -> int:
    vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
    if vectors["failed_count"]:
        print("vectors.json has failures; run scripts/check-devrel-maths.py first", file=sys.stderr)
        return 1
    # The page is now a hand-written one-line-per-fix table; only the evidence manifest is regenerated.
    _body, manifest = render(vectors)
    MANIFEST.write_text(
        json.dumps(
            {
                "generated_by": "scripts/build-devrel-math-page.py",
                "date": "2026-11-27",
                "page": str(PAGE).replace("\\", "/"),
                "repository": {"origin": "trilltino/raydium-docs-v1-tino", "upstream": "raydium-io/raydium-docs-v1", "branch": "main", "head": "5c612ee0c500b035676a5102c11f723ddce5ecc1", "working_tree": "dirty (uncommitted 2026-11-26 SDK pin follow-up plus this audit)", "baseline_68f5fdaf_present": True},
                "pass_bases": BASE,
                "vectors_file": str(VECTORS).replace("\\", "/"),
                "entries": manifest,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {MANIFEST} ({len(ENTRIES)} entries); {PAGE} is maintained by hand")
    return 0


if __name__ == "__main__":
    sys.exit(main())

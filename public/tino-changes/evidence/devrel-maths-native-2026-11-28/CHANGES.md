# Concise documentation change list — 52 maths entries

Each entry replaces the 2026-11-27 working-tree text, which is long, with the shortest text that is still correct. "Before" quotes the text as it stood at the commit each pass started from (AMM v4 `d6526b64`, CPMM `68f5fdaf`, CLMM `98a7fbc0`, user flows `c9b105a1`). Evidence and test results are in [REPORT.md](REPORT.md), not here.

Conventions for every "After": rates are per `1_000_000` unless stated; `⌈ ⌉` rounds up and `⌊ ⌋` rounds down; addresses, config values and dated observations are not written into prose.

## AMM v4

### MATH-AMMV4-001
**Location:** `docs/en/products/amm-v4/math.mdx` § Settlement step (PnL)
**Before:** "The 0.03% protocol share accrues into `need_take_pnl_coin` and `need_take_pnl_pc`. … reserves in the invariant are always computed **minus** accrued PnL, so `TakePnl` does not move the curve."
**After:** Swaps book no protocol fee. `Deposit`, `Withdraw` and `WithdrawPnl` first settle: with baseline `(x₀, y₀)` from `TargetOrders.calc_pnl_x/y` and current reserves `(x₁, y₁)`, both normalised to `sys_decimal_value`, the program sets `x₂ = ⌊√(x₀·y₀·x₁/y₁)⌋` and `y₂ = ⌊x₂·y₁/x₁⌋`. It then books `⌊(x₁ − x₂)·pnl_numerator/pnl_denominator⌋` to `need_take_pnl_pc` and the `y` equivalent to `need_take_pnl_coin`, both restored to native units. Booked amounts leave the reserves, so `√k` loses `pnl_numerator/pnl_denominator` of its growth and `k` loses slightly more. If either amount rounds to 0, nothing is booked. If `x₁·y₁` is below the baseline product, the instruction fails with `CalcPnlError`.
**Why:** Reserve reconstruction: a model that deducts 0.03% per swap drifts from the program between settlements and cannot predict the reserve drop at settlement.

### MATH-AMMV4-002
**Location:** `docs/en/products/amm-v4/math.mdx` § Fee convention; `docs/en/products/amm-v4/fees.mdx` § The one published tier
**Before:** "Deviations from these defaults are rare but do exist on a handful of legacy pools" / "A small number of early pools were created with different numerators".
**After:** Default fees are `swap_fee = 25/10_000` of the input and `pnl = 12/100` of the reserve growth booked at settlement. The 0.03% protocol and 0.22% LP shares of volume are first-order equivalents, not per-swap splits. `SetParams` can change both per pool, so read `AmmInfo.fees`.
**Why:** Quote accuracy: quotes must use the pool's own `AmmInfo.fees`, and LP-revenue models must treat 0.22% as an approximation.

### MATH-AMMV4-003
**Location:** `docs/en/products/amm-v4/fees.mdx` § How the split is computed
**Before:** "`pnl_portion` increments `AmmInfo.state_data.need_take_pnl_coin` or `need_take_pnl_pc` depending on which side is the swap input."
**After:** A swap deposits its whole input, fee included, into the vault and books nothing. Settlement books `need_take_pnl_pc` and `need_take_pnl_coin` together from reserve growth. See [Math § Settlement step](/docs/en/products/amm-v4/math#settlement-step-pnl).
**Why:** Fee accounting: an indexer that books protocol fees per swap in the input token will never reconcile with `need_take_pnl_*`.

### MATH-AMMV4-004
**Location:** `docs/en/products/amm-v4/math.mdx` § Worked example
**Before:** The settlement lines of the example said the protocol takes the 0.03% (`300_000` coin) from the swap.
**After:** Keep the swap lines (`fee 2_500_000`, `out 1_993_011_970`). Replace the settlement lines with: "The swap books nothing. At the next settlement: `x₂ = 1_998_004_493_014`, `y₂ = 1_000_998_749_998`, `pnl_pc = 299_401`, `pnl_coin = 150_000`. `k` goes from `2.000004995E24` after the swap to `2.000004396E24` after settlement."
**Why:** Reserve reconstruction: integrators get exact integers to test their settlement port against.

### MATH-AMMV4-005
**Location:** `docs/en/products/amm-v4/fees.mdx` § LP fee redemption; § Visualization
**Before:** "The value of an LP token grows monotonically as `(coin_reserve_effective, pc_reserve_effective)` grow."
**After:** Between settlements, the reserves behind each LP token grow by the whole swap fee. At settlement they fall by the booked protocol share, so reserves per LP token are not monotonic. In the $1,000 example, $997.50 enters the curve and $0.30 (12% of $2.50) is booked to the protocol later.
**Why:** Reserve reconstruction: a monitor that alerts on any fall in reserves per LP token fires on every settlement.

### MATH-AMMV4-006
**Location:** `docs/en/products/amm-v4/fees.mdx` § Collection, § PnL from OpenBook (historical); `docs/en/products/amm-v4/instructions.mdx` § `WithdrawPnl`; `docs/en/reference/glossary.mdx` § PnL
**Before:** "The operation does not move the curve — LPs should not see any price change across a `WithdrawPnl` call."
**After:** `WithdrawPnl` first settles. That books new PnL out of the reserves and lowers `k`; the price is unchanged up to rounding. It then transfers `need_take_pnl_coin` and `need_take_pnl_pc` and sets both to 0; the transfer does not move the curve. It fails with `TakePnlError` if either counter exceeds its vault balance. `total_pnl_coin` and `total_pnl_pc` are no longer updated; do not read them.
**Why:** Reserve reconstruction: reserves cached before a `WithdrawPnl` are stale after it.

### MATH-AMMV4-007
**Location:** `docs/en/products/amm-v4/math.mdx` § Deposit and withdraw math (new); `docs/en/products/amm-v4/instructions.mdx` § State-change matrix
**Before:** No formulas; the matrix showed only `+`/`−` signs.
**After:** All amounts use the reserves after settlement. Deposit with base coin pays `⌈max_coin·pc/coin⌉` pc; with base pc it pays `⌈max_pc·coin/pc⌉` coin. It mints `⌊base_amount·lp_amount/base_reserve⌋` LP. Withdraw pays `⌊amount·coin/lp_amount⌋` coin and `⌊amount·pc/lp_amount⌋` pc. `Deposit` with `lp_amount = 0`, or `Withdraw` with `amount ≥ lp_amount`, fails with `NotAllowZeroLP`. A zero output fails with `InvalidInput`.
**Why:** Transaction construction: the paired side rounds up, so a `max_pc_amount` sized from a floor estimate fails with `ExceededSlippage`.

### MATH-AMMV4-008
**Location:** `docs/en/products/amm-v4/math.mdx` § The invariant; § Direct swap math; § Precision rules
**Before:** "Every `Swap*` operation enforces `k' ≥ k` after adding the LP's fee share back into the reserves." / "`amount_in_after_fee = ceil(in_reserve × amount_out / (out_reserve − amount_out))`".
**After:** Reserves are vault balances minus `need_take_pnl_*`, with `N/D = swap_fee_numerator/swap_fee_denominator`. Exact input: `fee = ⌈in·N/D⌉` and `out = ⌊(in − fee)·R_out/(R_in + in − fee)⌋`. Exact output: `before_fee = ⌈R_in·out/(R_out − out)⌉` and `in = ⌈before_fee·D/(D − N)⌉`. `k' ≥ k` follows from this rounding; the handlers do not check it. A zero input or output fails with `InvalidInput`. `out ≥ R_out` fails with `InsufficientFunds`.
**Why:** Slippage enforcement: an exact-output quote that floors either division sets `max_amount_in` too low.

### MATH-AMMV4-009 — unnecessary
**Location:** `docs/en/products/amm-v4/math.mdx` § Order-book interaction (historical)
**Before:** "price_level(k) = curve_price × (1.0001 ^ k)" (constant-ratio grid).
**After:** Replace the section with: "The program no longer uses OpenBook. `MonitorStep` fails with `InvalidInstruction`, and no orders are placed." Remove the grid description.
**Why:** Transaction construction: integrators only need to know the order book plays no part in current quotes; the historical grid formula (Fibonacci steps, as corrected) adds nothing they can use.

### MATH-AMMV4-010
**Location:** `docs/en/products/amm-v4/fees.mdx` § Comparison table
**Before:** "CLMM `index=2` | LP 0.22% | 0.21% …"
**After:** Compare with the CLMM 0.25% tier, not a config index. Its LP share is `0.25% × (1 − protocol_fee_rate − fund_fee_rate)`, which is 0.21% at a 12% / 4% split. Read the tier's `AmmConfig` for current rates.
**Why:** Fee accounting: config indexes are not ordered by fee, so a hard-coded index selects the wrong tier.

### MATH-AMMV4-011
**Location:** `docs/en/products/amm-v4/fees.mdx` § Integrator notes; `docs/en/products/amm-v4/code-demos.mdx` § Pitfalls
**Before:** "Reserves are now vault-only, so you can quote against the vault balances directly."
**After:** The SDK's `computeAmountOut` matches `SwapBaseIn` for default-fee pools. The SDK's `computeAmountIn` uses the fixed `25/10_000` fee and rounds both divisions down; `SwapBaseOut` rounds both up. The SDK quote is below what the program charges, by up to 2 input units in 2,000 random cases. For example, one unit out of a 1,000,000,007 / 999,999,991 pool costs 3 on-chain against an SDK quote of 1. Add a slippage margin to `maxAmountIn`.
**Why:** Slippage enforcement: a zero-margin `maxAmountIn` taken from `computeAmountIn` fails with `ExceededSlippage`.

## CPMM

### MATH-CPMM-001
**Location:** `docs/en/products/cpmm/fees.mdx` § Rates and units; § Creator fee
**Before:** "`2500` ⇒ 0.25% of the relevant side (input or output, depending on `creator_fee_on`)" and "`creator_fee_rate` … `0` (default)".
**After:** The trade fee is always charged on the input. The creator fee is charged on the input or on the gross output, by `creator_fee_on` and direction. `protocol_fee_rate` and `fund_fee_rate` are shares of the trade fee. `creator_fee_share_rate` is the protocol's share of the accrued creator fee, taken at collection. Rates are admin-set per `AmmConfig` and have no protocol default; read them from the account. Example (trade `2_500`, creator `500` on the input, share `50_000`): $1,000 in pays a fee of $3.00, rounded up once and split $2.50 trade / $0.50 creator. At collection the protocol takes $0.025 of the creator fee and the creator keeps $0.475.
**Why:** Fee accounting: a quoter that applies the trade fee to the output side misprices every swap.

### MATH-CPMM-002
**Location:** `docs/en/products/cpmm/fees.mdx` § Protocol share of the creator fee
**Before:** Did not say how the share rate resolves when no `CreatorFeeShare` account exists.
**After:** At collection, the protocol takes `⌊creator_fee·share_rate/1_000_000⌋` and the creator gets the rest. `share_rate` comes from the `(creator, amm_config)` `CreatorFeeShare` account if one exists and is owned by the program. Otherwise it is `AmmConfig.creator_fee_share_rate`; a missing account does not mean 0. The rate applies to the whole accrued balance, including fees accrued before a rate change.
**Why:** Fee accounting: a creator-revenue estimate that treats a missing override as a zero share overstates payouts.

### MATH-CPMM-003
**Location:** `docs/en/products/cpmm/instructions.mdx` § `CollectProtocolFee`; `docs/en/products/cpmm/fees.mdx` § Collection operational flow
**Before:** "`pool_state.protocol_fees_token0 = 0` … Source counters zeroed".
**After:** `CollectProtocolFee` and `CollectFundFee` move `min(requested, accrued)` per token and lower the counter by that amount. The vault falls by the same amount, so the curve balance and the price do not change.
**Why:** Fee accounting: an indexer that zeroes the counters after a partial collection under-reports the remaining accrued fees.

### MATH-CPMM-004
**Location:** `docs/en/products/cpmm/math.mdx` § SwapBaseInput; § Worked example
**Before:** "`amount_out = y − floor(x·y / (x + amount_in_after_trade_fee))`".
**After:** `out = ⌊Δx_net·y/(x + Δx_net)⌋`, where `Δx_net` is the input less every input-side fee. Worked example: trade fee `2_500_000`, protocol `300_000`, fund `100_000`, `out = 1_993_011_970`.
**Why:** Quote accuracy: the old form rounds the output up, so a quoter using it promises one unit more than the program pays whenever the division is inexact.

### MATH-CPMM-005
**Location:** `docs/en/products/cpmm/math.mdx` § The invariant; § Fee model on the swap path
**Before:** "Every swap must leave `k' ≥ k` after accounting for trade fees credited to the LP … `k` therefore grows monotonically".
**After:** The program checks `(x + Δx_net)·(y − Δy_swapped) ≥ x·y`, using vaults net of booked protocol, fund and creator fees. `Δy_swapped` is before any output-side creator fee. The LP share of the trade fee joins `x` after the swap. Protocol and fund fees are always booked in the input token; only the creator fee can be booked in the output token.
**Why:** Reserve reconstruction: quoting from raw vault balances, without subtracting the booked fee counters, overstates both reserves.

### MATH-CPMM-006 — redundant
**Location:** `docs/en/products/cpmm/fees.mdx` § Which side of the trade the fees are taken from
**Before:** Section unchanged since `68f5fdaf`; the incorrect bullet is in § Rates and units.
**After:** No change here. The fix is the first sentence of MATH-CPMM-001.
**Why:** Fee accounting: one statement of the fee-side rule avoids conflicting copies.

### MATH-CPMM-007
**Location:** `docs/en/algorithms/slippage-and-price-impact.mdx` § Sizing `minAmountOut`; `docs/en/products/cpmm/code-demos.mdx`; `docs/en/integration-guides/aggregator.mdx`; `docs/en/reference/token-2022-support.mdx`; `docs/en/quick-start/deploy-cpmm-pool.mdx`
**Before:** "Its quotes can also differ from the program by one base unit, because the SDK rounds the trade fee and the creator fee separately."
**After:** With the creator fee on the input, the program rounds the combined fee up once: `⌈in·(trade + creator)/1_000_000⌉`. It then gives the creator `⌊total·creator/(trade + creator)⌋`. SDK `0.2.87-alpha` does the same. Delete the history of earlier SDK versions.
**Why:** Quote accuracy: a separately rounded fee can be one input unit high, which costs that unit's worth of output; on skewed pools that is many output units.

### MATH-CPMM-008
**Location:** `docs/en/quick-start/swap-from-cli.mdx` § The script; `docs/en/products/cpmm/code-demos.mdx` § Swap (base-input)
**Before:** "`CurveCalculator.swap` … This is the same math the program runs on-chain".
**After:** Quote with `raydium.cpmm.computeSwapAmount` (SDK `0.2.87-alpha`). It applies the program's fee-side rule and uses a creator rate of 0 when `enableCreatorFee` is false.
**Why:** Quote accuracy: calling `CurveCalculator` directly with the tier's creator rate misquotes disabled pools and `OnlyTokenA`/`OnlyTokenB` pools.

### MATH-CPMM-009
**Location:** `docs/en/products/cpmm/math.mdx` § SwapBaseOutput; `docs/en/products/cpmm/fees.mdx` § Interaction with Token-2022 transfer fees
**Before:** "The SDK's quoter accounts for all three so `minimum_amount_out` is denominated in what the user actually receives."
**After:** Exact input: the output transfer fee is subtracted after the curve, and `amount_received = out − transfer_fee(out)` must be `≥ minimum_amount_out`. Exact output: the program adds the inverse output transfer fee to the requested amount. Then, if the creator fee is on the output, it grosses up by `⌈out·1_000_000/(1_000_000 − creator_rate)⌉`. It inverts the curve, rounding up, adds the input fee by `⌈Δx·1_000_000/(1_000_000 − fee_rate)⌉`, and checks the input plus its transfer fee against `max_amount_in`. The SDK swap quote helpers apply no Token-2022 transfer fee.
**Why:** Slippage enforcement: on a transfer-fee mint an SDK quote overstates the received amount, so `minimum_amount_out` must be reduced by the transfer fee.

### MATH-CPMM-010
**Location:** `docs/en/products/cpmm/instructions.mdx` § `Initialize`; `docs/en/products/cpmm/accounts.mdx` § `PoolState`
**Before:** "So `lp_mint.supply == pool_state.lp_supply − 100` for the life of the pool."
**After:** `lp_supply = ⌊√(vault_0·vault_1)⌋`; the creator is minted `lp_supply − 100`, and `lp_supply < 100` fails with `InitLpAmountTooLess`. The 100 units count in `lp_supply` but are never minted, so the pool can never be emptied. `lp_mint.supply` can fall further below `lp_supply − 100`, because burns through the token program are not seen by `lp_supply`. Use `lp_supply` for pro-rata maths.
**Why:** Reserve reconstruction: pro-rata withdrawal amounts divide by `lp_supply`, not the mint supply; using the mint supply overstates each LP token's claim.

### MATH-CPMM-011
**Location:** `docs/en/products/cpmm/math.mdx` § Precision and overflow; `docs/en/products/cpmm/code-demos.mdx` § Deposit / Withdraw liquidity
**Before:** "Division rounds toward zero except for `SwapBaseOutput`'s `Δx_net`…"
**After:** Deposit amounts round up, but only when the rounded-down amount is non-zero; a side that rounds to 0 stays 0 and fails with `ZeroTradingTokens`. Withdrawal amounts round down. The SDK lowers the requested LP by `slippage` on deposit, and sets each withdrawal minimum to `(1 − slippage)` of the pro-rata amount.
**Why:** Transaction construction: a one-LP deposit into a skewed pool fails rather than charging one unit of the small side.

### MATH-CPMM-012
**Location:** `docs/en/products/cpmm/math.mdx` § Observation update rule; `docs/en/products/cpmm/accounts.mdx` § Observation
**Before:** "if since_last >= MIN_OBSERVATION_INTERVAL { let price0 = (vault1 << 32) / vault0 …" and "Samples are rate-limited … may share one observation".
**After:** Each swap passes the price from before the swap, `⌊y·2³²/x⌋` on fee-excluded vaults. The cumulative grows by `price × seconds since the last update`, wrapping modulo `2¹²⁸`. If the newest entry is under 15 s old, it is updated in place; otherwise the next of 100 slots is written. The first swap after initialisation only sets the timestamp. A TWAP is `(cum₁ − cum₀)/(t₁ − t₀)`, using wrapping subtraction.
**Why:** Reserve reconstruction: a TWAP that does not wrap, or that treats the newest entry's timestamp as final, returns wrong prices.

### MATH-CPMM-013
**Location:** `docs/en/ray/protocol-fees.mdx` § Separate CPMM creator fee; `docs/en/getting-started/faq.mdx` § Who receives CPMM creator fees?
**Before:** "The default creator rate is zero."
**After:** The creator-fee rate is set per `AmmConfig` when the config is created; it has no default. A pool accrues creator fees only when `enable_creator_fee` is true and its config's rate is non-zero.
**Why:** Fee accounting: integrators who assume a zero rate under-quote fees on every config that sets one.

### MATH-CPMM-014
**Location:** `docs/en/products/cpmm/instructions.mdx` § `CreateAmmConfig`
**Before:** "`protocol_fee_rate + fund_fee_rate <= FEE_RATE_DENOMINATOR_VALUE`" (only bound listed).
**After:** `trade_fee_rate + creator_fee_rate < 1_000_000`; `protocol_fee_rate ≤ 1_000_000`; `fund_fee_rate ≤ 1_000_000`; `protocol_fee_rate + fund_fee_rate ≤ 1_000_000`. These are `assert!`s, so a violation aborts the transaction without a named error. `UpdateAmmConfig` applies the same bounds.
**Why:** Transaction construction: the strict bound keeps the exact-output gross-up `1/(1_000_000 − trade − creator)` finite.

### MATH-CPMM-015
**Location:** `docs/en/reference/fee-comparison.mdx` § Network fees per typical operation
**Before:** "priority fees only overtake it above roughly 217,000 µLamports/CU on a single-signature 23,000-CU transaction".
**After:** Priority fee = `⌈cu_price·cu_limit/1_000_000⌉` lamports, which is 250 lamports at 10,000 µLamports/CU and 25,000 CU. It equals the 5,000-lamport base fee at `5_000·1_000_000/cu_limit` µLamports/CU. Measure your own compute units.
**Why:** Transaction construction: the priority fee scales with the CU limit you request, not with a published average.

## CLMM

### MATH-CLMM-001
**Location:** `docs/en/products/clmm/fees.mdx` § Fee tiers; `docs/en/products/clmm/ticks-and-positions.mdx` § Tick spacing
**Before:** "| 0 | `100` (0.01%) | 1 | … | 2 | `2_500` (0.25%) | 60 |" (index-to-tier table).
**After:** Each `AmmConfig` sets `trade_fee_rate`, `tick_spacing`, `protocol_fee_rate` and `fund_fee_rate`. Indexes are not ordered by fee, so read the config. One tick spacing `s` is a price step of `1.0001^s − 1`: 0.01%, 0.10%, 0.60% and 1.21% for `s` = 1, 10, 60 and 120.
**Why:** Fee accounting: hard-coded index-to-tier tables select the wrong config.

### MATH-CLMM-002
**Location:** `docs/en/products/clmm/math.mdx` § Fees on each step; § Single-tick swap step; § Worked example
**Before:** "`step_fee_amount = ceil(step_input * trade_fee_rate / 1_000_000)`" and "Active liquidity `L = 1_000_000 × 2^{64}`".
**After:**
- Exact input, fee on input: the price uses `⌊rem·(1_000_000 − f)/1_000_000⌋`. On a partial step the fee is `rem − amount_in`; on a full step it is `⌈amount_in·f/(1_000_000 − f)⌉`.
- Exact input, fee on output: the fee is `⌈gross_out·f/1_000_000⌉`. On a partial step the whole remainder is the input.
- Exact output, fee on input: the fee is `⌈amount_in·f/(1_000_000 − f)⌉`.
- Exact output, fee on output: the step targets `⌈rem·1_000_000/(1_000_000 − f)⌉`, and the net output equals the request.

Inputs round up and outputs round down. In the worked example, set `L = 1_000_000` (raw). The result is `amount_in 999`, `fee 1`, `out 998`, and reaching tick −60 takes 3,005 token0.
**Why:** Quote accuracy: a fixed `⌈in·f⌉` rule mis-sizes fees on partial steps and on fee-on-output pools.

### MATH-CLMM-003
**Location:** `docs/en/products/clmm/fees.mdx` § Why fees are per-side; § Per-swap fee split
**Before:** "**fees accrue in whichever token** is the input" and "If a user swaps token0 → token1, `fee_growth_global_0_x64` rises".
**After:** Fees accrue in the input token for `FromInput` pools, and always in token0 or token1 for `Token0Only`/`Token1Only` pools. Per step: protocol `⌊fee·protocol_rate/1_000_000⌋`, fund `⌊fee·fund_rate/1_000_000⌋`, and LP the remainder, adding `⌊lp·2⁶⁴/L⌋` to fee growth. With `L = 0` the LP remainder goes to the protocol counter. SDK `0.2.87-alpha` `SwapState.splitFee` drops that remainder instead of adding it to `protocolFee`.
**Why:** Fee accounting: an indexer that infers the fee token from the swap direction misbooks every swap on `Token0Only`/`Token1Only` pools.

### MATH-CLMM-004
**Location:** `docs/en/products/clmm/math.mdx` § Interaction with the LP curve
**Before:** "Cross tick `t_cross` (apply LP `liquidity_net` change first …) 2. Fill any limit orders … the limit-order portion of the trade is fee-free".
**After:** The swap moves along the curve to tick `t` and fills the orders at `t`. It crosses `t` only once those orders are fully consumed. The order fill pays the swap fee, split like a curve step.
**Why:** Quote accuracy: a quoter that crosses first, or treats order fills as fee-free, overstates output.

### MATH-CLMM-005
**Location:** `docs/en/products/clmm/fees.mdx` § Choosing parameters; `docs/en/products/clmm/instructions.mdx` § `CreateDynamicFeeConfig`
**Before:** "Default ranges that have worked in pilot pools: `filter_period` 30 – 60 s … `dynamic_fee_control` 1_000 – 50_000" and "`reduction_factor: u16 // 1..10_000`".
**After:** Validity rules: `filter_period > 0`; `decay_period > filter_period`; `reduction_factor` in `1..=9_999`; `dynamic_fee_control` in `1..=99_999`; `max_volatility_accumulator × tick_spacing ≤ u32::MAX`. Read live values from the `DynamicFeeConfig` and pool accounts. Remove the "pilot pool" ranges.
**Why:** Transaction construction: `reduction_factor = 10_000` or `dynamic_fee_control = 100_000` fail validation.

### MATH-CLMM-006
**Location:** `docs/en/products/clmm/math.mdx` § Matching step
**Before:** "`filled_amount = total_amount × (1 − tick_now.unfilled_ratio_x64 / order.unfilled_ratio_x64)`".
**After:** On a partial fill, `remaining = ⌊settle_base·tick_ratio/order_ratio⌋` and `filled = settle_base − remaining`. Output is paid on `filled − 1` when the division is inexact, and the held-back unit is paid at full settlement. A tick phase two or more ahead of the order settles the whole `settle_base`.
**Why:** Fee accounting: a settlement estimate that uses the real-number ratio pays one unit too much on most partial fills.

### MATH-CLMM-007
**Location:** `docs/en/products/clmm/math.mdx` § Dynamic fee derivation; § Accumulator update
**Before:** The surcharge as a real-number fraction, and decay as `vol_ref = vol_acc × reduction_factor / 10_000` without rounding.
**After:** `surcharge = min(⌈dynamic_fee_control·(va·tick_spacing)²/10¹³⌉, 100_000)`; `total = min(base + surcharge, 100_000)`. Once per swap, before the first step: if `Δt < filter_period`, nothing changes. If `filter_period ≤ Δt < decay_period`, then `vol_ref = ⌊va·reduction_factor/10_000⌋` and the reference tick and time reset. If `Δt ≥ decay_period`, `vol_ref = 0`. The tick-spacing index is `⌊tick/tick_spacing⌋`, rounding toward −∞. SDK `0.2.87-alpha` `SwapState.computeDynamicFeeRate` throws when `va·tick_spacing > 94_906_265`, where the program returns the capped rate; compute the square with `BigInt` until this is fixed.
**Why:** Quote accuracy: a dynamic-fee quoter that rounds the surcharge down, or truncates negative ticks toward zero, under-quotes the fee.

### MATH-CLMM-008
**Location:** `docs/en/products/clmm/ticks-and-positions.mdx` § "In-range" vs "out-of-range"
**Before:** "Does **not** earn swap fees. - **Does** continue to accrue rewards if the pool's reward streams emit".
**After:** Out-of-range positions earn neither fees nor rewards. When no liquidity is in range, emissions are credited to no one. After `end_time`, the stream authority can recover the remainder with `CollectRemainingRewards`.
**Why:** Fee accounting: a reward estimate that credits out-of-range positions overstates their yield.

### MATH-CLMM-009
**Location:** `docs/en/products/clmm/ticks-and-positions.mdx` § When an array is created
**Before:** "the **first** position that references any tick inside it initializes the array, paying the rent".
**After:** Opening a position creates at most the two tick arrays that hold its endpoints. Ticks between them are not initialised, so a wide position costs no more rent than a narrow one. Swaps never create arrays.
**Why:** Transaction construction: rent estimates for wide positions should count two arrays, not every array in the range.

### MATH-CLMM-010
**Location:** `docs/en/products/clmm/accounts.mdx` § `TickArrayBitmapExtension`
**Before:** "Full-range positions (e.g., `(MIN_TICK, MAX_TICK)`) require it".
**After:** The default bitmap reaches `±512·60·tick_spacing` ticks, which covers `MAX_TICK = 443_636` when `tick_spacing ≥ 15`. Below that, ticks past the default range need the extension, which every pool creates at initialisation. Always pass it.
**Why:** Transaction construction: swaps and positions near the price bounds fail without the extension account.

### MATH-CLMM-011
**Location:** `docs/en/products/clmm/instructions.mdx` § `CollectProtocolFee` / `CollectFundFee`; `docs/en/products/clmm/fees.mdx` § Admin collection
**Before:** "Sweep `protocol_fees_token_{0,1}` to a recipient."
**After:** Each collection moves `min(requested, accrued)` per token and lowers the counter by that amount.
**Why:** Fee accounting: same as MATH-CPMM-003.

### MATH-CLMM-012
**Location:** `docs/en/products/clmm/math.mdx` § Numerical robustness
**Before:** "A swap that would push past either bound reverts with `SqrtPriceLimitOverflow`."
**After:** A swap stops when the amount is used up or the price reaches `sqrt_price_limit_x64`, so a partial fill is a normal result. `SqrtPriceLimitOverflow` means the limit is on the wrong side of the current price or outside `(MIN_SQRT_PRICE_X64, MAX_SQRT_PRICE_X64)`.
**Why:** Slippage enforcement: check `other_amount_threshold` against the amount actually swapped, not the amount requested.

### MATH-CLMM-013
**Location:** `docs/en/products/clmm/code-demos.mdx` § Create a CLMM pool
**Before:** The demo said the creator pays a pool-creation fee defined by `AmmConfig`.
**After:** CLMM charges no pool-creation fee; the creator pays only rent for the new accounts.
**Why:** Transaction construction: no fee-receiver account or SOL budget is needed for a fee.

## User flows

### MATH-UFLOW-001
**Location:** `docs/en/user-flows/choosing-a-pool-type.mdx` § 3; `docs/en/user-flows/migrate-amm-v4-to-cpmm.mdx` § Why migrate
**Before:** "If your pair trades heavily, the LP-fee uplift can justify migration."
**After:** At a 0.25% trade fee, CPMM LPs get `0.25% × (1 − protocol − fund)` of volume, which is 0.21% at a 12% / 4% split. AMM v4 LPs get about `0.25% × 88% = 0.22%`. CPMM does not give LPs a larger share by default.
**Why:** Fee accounting: migration models must not assume an LP-fee uplift.

### MATH-UFLOW-002 — unnecessary
**Location:** `docs/en/user-flows/choosing-a-pool-type.mdx` § Worked example
**Before:** "CPMM 0.25% … ~27% … CLMM 0.25%, ±5% range … ~110% … AMM v4 … ~18%".
**After:** Remove the APR table. Keep one line: "Fee income ≈ volume × LP fee share × (your liquidity / pool liquidity)."
**Why:** Content boundary: assumed-volume APR figures are market illustration, not integration data. The corrected arithmetic (7.665% CPMM, 13.383% AMM v4) is right but serves no integrator.

### MATH-UFLOW-003 — unnecessary (keep the deletion)
**Location:** `docs/en/user-flows/choosing-a-pool-type.mdx` § 1
**Before:** "CLMM's fee capture per dollar is 4–40× higher than CPMM on the same pair at the same nominal fee tier."
**After:** Deleted; no replacement text.
**Why:** Content boundary: an unsourced return multiplier is a performance claim.

### MATH-UFLOW-004 — redundant
**Location:** `docs/en/user-flows/add-remove-liquidity.mdx` § Remove liquidity from a CPMM pool
**Before:** "Small rounding dust can remain after withdrawal. This is normal for constant-product pools."
**After:** Withdrawals round down, and Token-2022 transfer fees are deducted on receipt. See [CPMM instructions § Withdraw](/docs/en/products/cpmm/instructions#withdraw).
**Why:** Transaction construction: set withdrawal minimums net of transfer fees. The full rule lives on the CPMM page (MATH-CPMM-010/011).

### MATH-UFLOW-005
**Location:** `docs/en/user-flows/burn-and-earn.mdx` § Supported pool types; § Verifying a lock
**Before:** "For CLMM, only positions spanning the full price range should be locked."
**After:** CPMM locks take any `lp_amount`, so partial locks are possible. CLMM locks a whole position NFT. Compute a pool's locked share yourself from its lock records and `lp_supply`.
**Why:** Reserve reconstruction: a "locked %" must be computed per pool from lock records.

### MATH-UFLOW-006
**Location:** `docs/en/user-flows/buying-a-launchlab-token.mdx` § Understand the curve mechanics
**Before:** "Every buy moves the price up; every sell moves it down."
**After:** On a fixed-price curve the price does not move. On the other curve types each buy raises the price and each sell lowers it.
**Why:** Quote accuracy: slippage on fixed-price launches comes only from the fee and the remaining supply, not from price movement.

### MATH-UFLOW-007
**Location:** `docs/en/user-flows/earn-referral-fees-launchlab.mdx` § What you earn
**Before:** "Recipient buys the linked token | 0.1% of the trade value".
**After:** The referral fee is `share_fee_rate` per 1,000,000 of the quote amount; the UI uses `10_000`, which is 1%. It is paid in the quote token within the trade; there is nothing to claim.
**Why:** Fee accounting: 0.1% understates referral income tenfold.

### MATH-UFLOW-008 — unnecessary
**Location:** `docs/en/user-flows/creating-a-launchlab-token.mdx` § Configuration options; `docs/en/user-flows/buying-a-launchlab-token.mdx` § Slippage
**Before:** "The minimum graduation threshold is **24 SOL**" and "A reasonable starting point for most launches is 1–3%".
**After:** Limits come from the LaunchLab `GlobalConfig` and the UI, and they change; read them before creating a launch. Remove the dated SOL figures and UI defaults.
**Why:** Transaction construction: hard-coded limits go stale and cause rejected creations.

### MATH-UFLOW-009 — blocked
**Location:** `docs/en/products/launchlab/vesting.mdx` § Schedule shape; `docs/en/user-flows/creating-a-launchlab-token.mdx` § Vesting; `docs/en/products/launchlab/instructions.mdx` § `Buy`
**Before:** "`start_time`, which the program records as `block_time + cliff_period` at the moment fundraising successfully en[ds]".
**After:** `start_time` is recorded on the pool when fundraising completes; read `vesting_schedule.start_time` rather than computing it. Make no claim about which instruction sets it until the closed-source program confirms it.
**Why:** Transaction construction: claim schedulers should read the stored `start_time`, which removes the ambiguity.

### MATH-UFLOW-013 — partially verified
**Location:** `docs/en/products/launchlab/vesting.mdx` § Worked example
**Before:** "The program sets `start_time = 2027-01-01 + 180 days = 2027-06-30`", then 17,260,274 treated as the exact claimed amount.
**After:** `unlocked = total × elapsed / unlock_period`. The program's rounding direction is not public, so show `≈ 17,260,274` at 90 days and `≈ 51,780,822` at 270 days.
**Why:** Fee accounting: claim reconciliation can be off by one unit until the rounding is confirmed.

### MATH-UFLOW-010 — redundant
**Location:** `docs/en/user-flows/how-creator-fees-work.mdx` § Phase 2
**Before:** "CPMM creator fees accrue only when the selected `AmmConfig` has a non-zero creator-fee rate."
**After:** Creator fees accrue when `enable_creator_fee` is true and the config rate is non-zero. At collection, the protocol share is deducted (see [CPMM fees § Protocol share of the creator fee](/docs/en/products/cpmm/fees#protocol-share-of-the-creator-fee)).
**Why:** Fee accounting: creators receive the accrued amount minus the protocol share, not the gross.

### MATH-UFLOW-011
**Location:** `docs/en/user-flows/migrate-amm-v4-to-cpmm.mdx` § Common concerns
**Before:** "Withdraw and deposit in smaller slices if your position is large relative to pool TVL."
**After:** Two pools at different price ratios cannot both take a withdrawn pair in full, so one token can be left over. Splitting a trade into slices on one constant-product pool does not reduce total price impact, and it adds transaction fees.
**Why:** Transaction construction: plan for the leftover token, and do not expect slicing to save on price impact.

### MATH-UFLOW-012 — unnecessary (keep the deletion)
**Location:** `docs/en/user-flows/creating-a-launchlab-token.mdx` § What creation costs
**Before:** "~0.05–0.1 SOL for creation" / "without an early buy, sniping bots may capture all early tokens at near-zero cost".
**After:** Deleted. Keep: "Review the exact balance changes before signing."
**Why:** Transaction construction: unsourced costs mislead budgeting, and the sniping claim contradicts a curve that prices every buy.

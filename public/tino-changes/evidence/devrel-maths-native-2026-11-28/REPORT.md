# Raydium maths documentation: native verification of the 52 changes (2026-11-28)

The changes under review are the 52 entries in `docs/en/resources/devrel-edits/math-and-fee-corrections.mdx` (manifest: `public/tino-changes/evidence/devrel-maths-audit-2026-11-27/manifest.json`). The concise replacement text is in [CHANGES.md](CHANGES.md). The regression tests are in [tests/](tests/) and the raw logs in [logs/](logs/). Nothing was committed, pushed, published or deployed. No transaction was signed or sent.

## Outcome

| Class | Count | Entries |
|---|---|---|
| Verified through native execution | 23 | AMMV4-001, 002, 003, 004, 005, 007, 008, 011 · CPMM-002, 004, 005, 007, 008, 009, 010, 012 · CLMM-002, 003, 004, 006, 007, 010 · UFLOW-011 |
| Verified through source inspection | 9 | AMMV4-006 · CPMM-003, 013, 014 · CLMM-008, 009, 011, 012, 013 |
| Partially verified | 11 | AMMV4-010 · CPMM-001, 011, 015 · CLMM-001, 005 · UFLOW-001, 005, 006, 007, 013 |
| Incorrect | 0 | No change was found to state the program wrongly |
| Unnecessary or redundant | 8 | AMMV4-009 · CPMM-006 · UFLOW-002, 003, 004, 008, 010, 012 |
| Blocked | 1 | UFLOW-009 |

Total: 52. UFLOW-003 and UFLOW-012 are correct deletions that need no replacement text. The program rules behind the redundant CPMM-006, UFLOW-004 and UFLOW-010 were still executed natively.

The testing found three SDK problems that the 52 changes did not record. Each affects integrators:

1. **CLMM `SwapState.computeDynamicFeeRate` throws** (SDK `0.2.87-alpha`) once `volatility_accumulator × tick_spacing > 94,906,265` (√2⁵³). It squares a JS `number` and passes it to `new BN()`. The program returns the capped rate there. It threw in 2,929 of 3,000 seeded cases, and every case below the bound matched the program exactly.
2. **CLMM `SwapState.splitFee` drops the LP remainder when liquidity is 0.** The program adds it to `protocol_fee` (961 against the SDK's 120 for a 1,001-unit fee). Swap outputs are unaffected; the simulated fee breakdown is wrong.
3. **AMM v4 `computeAmountIn` quoted below the program in all 2,000 random cases**, by up to 2 input units. This confirms MATH-AMMV4-011 and gives its size.

## Sources and versions

| Repository | Commit | Upstream HEAD on 2026-11-28 | Role |
|---|---|---|---|
| `raydium-io/raydium-amm` | `9c54069c6bd86d52cd6622705b98c274ee33ba4a` (2026-11-18) | same | AMM v4 program (`solana-program =3.0.0`, `spl-token 9.0.0`) |
| `raydium-io/raydium-cp-swap` | `3d69122790e97cd6aff24e8ba95940793773f58c` (2026-11-01) | same | CPMM program (`anchor-lang =1.0.2`) |
| `raydium-io/raydium-clmm` | `6d7a0f82d2f293c553c69aaf943377367c6c4cc6` (2026-10-27) | same | CLMM program (`anchor-lang =1.0.2`) |
| `raydium-io/raydium-sdk-V2` | `44d856ae7cfd2a25fa3b62724a564502978d7589` (2026-11-25) | same | Source for npm `@raydium-io/raydium-sdk-v2@0.2.87-alpha` |
| npm `@raydium-io/raydium-sdk-v2` | `0.2.87-alpha` and `0.2.85-alpha` | — | Executed SDK builds |
| `raydium-io/raydium-idl` | `e7e0c96fe77bcf6a020b84a44c47a722aac8e359` | same | Interface check |
| `raydium-io/raydium-cpi` | `115df2779d53bacc7db9d0be2773a4b48a6d372b` | same | LP-lock CPI interface (UFLOW-005) |
| `raydium-docs-v1` (this repo) | `5c612ee0` plus uncommitted working tree | — | Text under review |

Toolchain: `rustc 1.99.0`, `cargo 1.99.0`, Node `v22.18.0`, Windows 11 host. No deployed-binary hash was compared, so whether these sources match the deployed programs is not established. Closed-source programs (LaunchLab, LP-Lock, Stable AMM, farms) were checked only through the SDK and the CPI/IDL interfaces.

## How the tests ran

The regression tests are mounted as `#[cfg(test)]` child modules inside each program crate, so they call the real functions: `Processor::calc_take_pnl`, `Calculator::*`, `InvariantToken`/`InvariantPool`, `CurveCalculator::*`, `Fees::*`, `PoolState::*`, `ObservationState::update`, `swap_math::compute_swap`, `SwapState::spilt_fees`, `SwapState::compute_dynamic_fee_rate`, `LimitOrderState::settle_filled_order`, `DynamicFeeInfo::*` and `spl_token_2022` `TransferFeeConfig`. The `*_parity_dump` tests write seeded program outputs to CSV. `tests/sdk_parity.cjs` recomputes every row with the published SDK builds and compares field by field.

```bash
# mount (one line appended per crate):
#   raydium-amm/program/src/processor.rs               #[cfg(test)] #[path = "amm_v4_doc_regression.rs"] mod amm_v4_doc_regression;
#   raydium-cp-swap/programs/cp-swap/src/lib.rs        #[cfg(test)] mod cpmm_doc_regression;
#   raydium-clmm/programs/amm/src/instructions/swap.rs #[cfg(test)] #[path = "clmm_doc_regression.rs"] mod clmm_doc_regression;
export DOC_PARITY_OUT=<dir> PROPTEST_RNG_SEED=20261128
cargo test -p raydium-cp-swap --lib          # in raydium-cp-swap
cargo test --lib                             # in raydium-amm
cargo test -p raydium-clmm --lib             # in raydium-clmm
node tests/sdk_parity.cjs <dir> <node_modules with 0.2.87-alpha> <node_modules with 0.2.85-alpha>
py scripts/check-devrel-maths.py --check     # independent Python port, from this repo
```

## Results

| Suite | Expected | Actual | Log |
|---|---|---|---|
| CPMM `cargo test -p raydium-cp-swap --lib` | all pass | **33 passed, 0 failed** (21 upstream, 12 regression, including 2 × 4,000-case property tests) | `logs/test-cpswap.log` |
| CPMM slicing test (UFLOW-011) | 10 slices ≤ 1 trade | **passed**: 181,389,821,918 ≤ 181,404,864,741 | `logs/test-cpswap-uflow011.log` |
| AMM v4 `cargo test --lib` | regression tests pass | **21 passed, 1 failed**. All 10 regression tests passed, including 2 × 2,000-case property tests. The failure is the upstream `processor::test::test_calc_take_pnl`: its fixture's reserves are below its own baseline, so `calc_take_pnl` returns `Custom(37)` = `CalcPnlError` and the test's `unwrap()` panics. This fails at the pinned commit with no change from this audit, and it exercises the documented guard. | `logs/test-amm.log` |
| CLMM `cargo test -p raydium-clmm --lib` | all pass | **209 passed, 0 failed, 1 ignored** (upstream exhaustive sweep, `#[ignore]` upstream). Includes 71 upstream limit-order tests and 9 regression tests, among them a 3,000-case `compute_swap` rounding property test. | `logs/test-clmm.log` |
| SDK parity `node tests/sdk_parity.cjs` | program behaviour reproduced | **17 PASS, 2 FAIL**. The 2 failures are SDK defects 1 and 2 above; the script asserts program behaviour, so it exits 1. | `logs/test-sdk-parity.log` |
| Python port `check-devrel-maths.py --check` | 99 vectors pass | **99 vectors, 0 failed** | `logs/python-port-check.log` |
| Public API read `GET /main/clmm-config` | — | 18 configs; index 1 = 0.25% / spacing 60; index 5 = 0.05% / spacing 1; indexes 0 and 2 are not returned; all at 12% / 4% | `logs/api-clmm-config.log` |

SDK parity detail (6,000 CPMM, 6,000 CLMM step, 3,000 dynamic-fee and 4,000 AMM v4 seeded cases):

| Check | SDK 0.2.87-alpha | SDK 0.2.85-alpha |
|---|---|---|
| CPMM `CurveCalculator.swapBaseInput/Output`, all 8 result fields | 0 / 6,000 mismatches | 1,077 mismatches, all creator-fee-on-input exact-input; fee at most 1 input unit high, worst output shortfall 311 units |
| CPMM `computeSwapAmount` fee side (5 cases) and disabled pool | correct | wrong side 2/5; charges a creator fee on a disabled pool |
| AMM v4 `computeAmountOut` vs `SwapBaseIn` | 0 / 2,000 mismatches | — |
| AMM v4 `computeAmountIn` vs `SwapBaseOut` | SDK lower in 2,000 / 2,000, by up to 2 units | — |
| CLMM `SwapMathUtil.computeSwap` (sqrt price, in, out, fee) | 0 / 6,000 mismatches | — |
| CLMM `computeDynamicFeeRate` | exact on the 71 cases that return; throws on 2,929 | — |
| CLMM `splitFee`, `L = 0` | protocol 120 (program 961) | — |
| CLMM `LimitOrderMath.settleFilledOrder` | 666, then 334 (program 666 + 334) | — |
| Token-2022 `getTransferAmountFee` (1%, cap 5,000) | 101 / 100 / 5,000, matching `spl-token-2022` | — |
| LaunchLab `FixedPriceCurve` / constant-product curve / `shareFeeRate` | constant price / rising price / 1% | — |

## Verification matrix

"Native" means the claim was executed against the program crate's own function (and the SDK, where stated). "Source" means it was read at the pinned commit; those claims need instruction accounts that a unit test cannot supply.

| ID | Claim (short) | Class | Evidence |
|---|---|---|---|
| AMMV4-001 | Settlement books α of √k growth; zero guard; `CalcPnlError` | Verified, native | `ammv4_001_*`: k ×4 removes 15.52% of k-growth; 6/9 and 9/6 decimals; dust books 0; below baseline → `CalcPnlError`; 2,000 random histories, no panic |
| AMMV4-002 | 0.03% / 0.22% are economic equivalents; defaults | Verified, native | Defaults 25/10,000, 25/10,000 and 12/100 asserted from `Fees::initialize`; equivalence via AMMV4-004 numbers |
| AMMV4-003 | Booked in both tokens, from growth | Verified, native | Both counters move together or not at all (`ammv4_001_*`, `ammv4_004`) |
| AMMV4-004 | Worked example | Verified, native | fee 2,500,000; out 1,993,011,970; booked 299,401 / 150,000 |
| AMMV4-005 | LP value not monotonic; $1,000 visualisation | Verified, native | Reserves fall at settlement (`ammv4_004`); 12% × $2.50 = $0.30 |
| AMMV4-006 | `WithdrawPnl` lowers k via settlement; `TakePnlError`; `total_pnl_*` | Verified, source | `processor.rs` L1495–1536; settlement part executed natively. History of `total_pnl_*` is unnecessary (CHANGES.md) |
| AMMV4-007 | Deposit/withdraw formulas and rounding | Verified, native | `InvariantToken`/`InvariantPool`: 20,000,000 (floor 19,999,999), 14,142,135, 707,106 |
| AMMV4-008 | Exact-output rounding, guards, no explicit k check | Verified, native | 1 out → 3 in; 1,993,011,970 out → 1,000,000,000 in; 2,000-case round trip; guards at `processor.rs` L1997–2026, L2209–2238 |
| AMMV4-009 | Historical grid uses Fibonacci steps | Unnecessary | `Calculator::fibonacci(7)` = 0,1,2,3,5,8,13 (native); `MonitorStep` → `InvalidInstruction` (L2999). Historical only |
| AMMV4-010 | Compare with CLMM 0.25% tier; LP 0.21% | Partially verified | Arithmetic exact; API on 2026-11-28 shows 0.25% at index 1 with 12% / 4%. Not read from on-chain accounts |
| AMMV4-011 | SDK `computeAmountIn` floors; program ceils | Verified, native + SDK | SDK below program in 2,000 / 2,000 cases (≤ 2 units); 1-unit case SDK 1 vs program 3 |
| CPMM-001 | Tier values; $1,000 creator-fee example | Partially verified | Example native (2.5M / 0.5M / 25k / 475k). The 25-tier values are a 2026-11-21 observation, not re-read; removed from the replacement text |
| CPMM-002 | Share-rate resolution and floor rounding | Verified, native | `split_creator_fee_shared_amount` 19→0, 20→1, rate > 1e6 rejected; `settle_creator_fee`; `resolve_creator_fee_share_rate` source |
| CPMM-003 | Collection moves `min(requested, accrued)` | Verified, source | `collect_protocol_fee.rs` L85–86, `collect_fund_fee.rs` L83–84 |
| CPMM-004 | SwapBaseInput formula, worked example | Verified, native | out 1,993,011,970; old form 1,993,011,971 |
| CPMM-005 | Invariant check on fee-excluded vaults | Verified, native | `vault_amount_without_fee`, `InsufficientVault`; 4,000-case property test |
| CPMM-006 | Fee side | Unnecessary (redundant) | Rule verified natively (`is_creator_fee_on_input` matrix); the fix belongs in CPMM-001 |
| CPMM-007 | Combined fee rounding; SDK 0.2.85 vs 0.2.87 | Verified, native + SDK | Program 3 vs split 4; 4,000-case gap ∈ {0,1}; 0.2.87 = program on 6,000 cases; 0.2.85 off in 1,077 |
| CPMM-008 | `computeSwapAmount` fee side and disabled pool | Verified, SDK executed | 0.2.87 correct; 0.2.85 wrong side 2/5 and charges disabled pools |
| CPMM-009 | Exact-output gross-up; Token-2022 order | Verified, native | Creator gross-up 1,000,501; `TransferFeeConfig` fee and inverse fee; SDK fee 101 / 100 / 5,000; order from `swap_base_output.rs` |
| CPMM-010 | Initial LP, 100-unit lock | Verified, native | `initialize.rs` expression with the crate's `U128`: 1,414,213,462 / 0 / `InitLpAmountTooLess`. The 226-of-615 gap count is an observation and is dropped |
| CPMM-011 | Deposit ceiling only when non-zero; SDK slippage | Partially verified | Program side native (3, 0); SDK slippage source only (`cpmm.ts` L648–653) |
| CPMM-012 | Observation update rule | Verified, native | First call stamps only; < 15 s in place; ≥ 15 s next slot; wraps mod 2¹²⁸ |
| CPMM-013 | Creator rate has no default | Verified, source | `create_amm_config(…, creator_fee_rate)` argument; share rate left zero-initialised |
| CPMM-014 | Config rate bounds | Verified, source | `lib.rs` L106–109 `assert!`s; `update_config.rs` L43–68 |
| CPMM-015 | Priority-fee arithmetic | Partially verified | Arithmetic exact (250; 200,000). Solana runtime formula, not Raydium code; CU figures not measured |
| CLMM-001 | Tiers, split, price steps | Partially verified | Price steps native (`get_sqrt_price_at_tick`); index-to-tier mapping from the API, not on-chain; removed from the replacement text |
| CLMM-002 | Step fee on every branch | Verified, native + SDK | All branches; worked example 999 / 1 / 998 and 3,005; `L = 1e6·2⁶⁴` → all fee; 3,000-case rounding property; SDK = program on 6,000 |
| CLMM-003 | Fee split, `L = 0`, fee token | Verified, native | 120 / 40 / 841; `L = 0` → 961 protocol; `is_fee_on_input`/`is_fee_on_token0` matrix. SDK gap: SDK defect 2 |
| CLMM-004 | Orders fill before crossing; pay the fee | Verified, native + source | 71 upstream limit-order tests pass; `swap.rs` L672–725 (match, then `cross` only if no orders remain) |
| CLMM-005 | Dynamic-fee parameter ranges | Partially verified | `validate_params` bounds native; live-config observations not re-read and removed from the replacement text |
| CLMM-006 | Limit-order settlement hold-back | Verified, native + SDK | 333 remaining / 666 paid; full settle repays the unit; phase-behind rejected; SDK identical |
| CLMM-007 | Dynamic fee, reference update, index | Verified, native + SDK | 0 / 63 / 24,999 / 1 / cap; Δt 29/30/899/900; floor 61,728; index −1/−1/−2/0/−2/−3; SDK exact where it returns (defect 1) |
| CLMM-008 | Out of range earns no rewards | Verified, source | `pool.rs` `update_reward_infos`: growth only if `liquidity != 0` |
| CLMM-009 | Width does not change rent | Verified, source | `open_position.rs` L265–278: lower and upper arrays only |
| CLMM-010 | Default bitmap reach | Verified, native | `max_tick_in_tickarray_bitmap(15) ≥ 443,636 > (14)` |
| CLMM-011 | Collection `min` | Verified, source | `collect_protocol_fee.rs` L75–76, `collect_fund_fee.rs` L71–72 |
| CLMM-012 | Price limit → partial fill | Verified, source | `swap.rs` L519–525 (`SqrtPriceLimitOverflow` conditions), L571 loop condition |
| CLMM-013 | No pool-creation fee | Verified, source | `AmmConfig` has no fee field; `create_pool.rs` makes no fee transfer |
| UFLOW-001 | LP shares 0.21% / 0.22% | Partially verified | Arithmetic exact; rates are config values |
| UFLOW-002 | Fee-APR example | Unnecessary | Arithmetic reproduced (Python); assumption-driven illustration |
| UFLOW-003 | Remove the 4–40× claim | Unnecessary (keep deletion) | No source or dataset supports the claim |
| UFLOW-004 | CPMM withdrawal rounding | Unnecessary (redundant) | Rule verified natively under CPMM-010/011 |
| UFLOW-005 | Partial CPMM locks | Partially verified | `raydium-cpi` `lock_cp_liquidity(lp_amount: u64)`; LP-Lock source not public |
| UFLOW-006 | Fixed-price vs moving curves | Partially verified | SDK `FixedPriceCurve` constant, constant-product curve rising; LaunchLab source not public |
| UFLOW-007 | Referral rate 1% | Partially verified | SDK `Curve.calculateFee(1e9, 10_000)` = 1e7; payout path closed-source |
| UFLOW-008 | LaunchLab SOL config and UI defaults | Unnecessary | Dated observations; not re-observed |
| UFLOW-009 | When the vesting clock starts | Blocked | Sample-based inference; needs LaunchLab source |
| UFLOW-013 | Vesting example rounding | Partially verified | Dates exact; rounding direction needs LaunchLab source |
| UFLOW-010 | Creator guide accrual | Unnecessary (redundant) | Verified natively under CPMM-002 |
| UFLOW-011 | Ratio remainder; slicing | Verified, native | Ten slices give 15,042,823 fewer output units than one trade |
| UFLOW-012 | Remove creation-cost and sniping claims | Unnecessary (keep deletion) | Nothing to test |

## Rejected, redundant and unnecessary

- **Rejected as incorrect:** none.
- **Redundant**, folded into another entry or replaced by a link: CPMM-006 (into CPMM-001), UFLOW-004 (link to CPMM), UFLOW-010 (link to CPMM-002). AMMV4-003 is kept on the Fees page but cut to two sentences that link to the Math page.
- **Unnecessary:**
  - AMMV4-009: historical grid. Replace with one line saying OpenBook is not used.
  - UFLOW-002: APR table.
  - UFLOW-008: dated SOL limits and UI defaults.
- **Correct deletions with no replacement:** UFLOW-003, UFLOW-012.
- **Unnecessary parts inside valid entries**, removed from the replacement text:
  - Every dated mainnet census: the 3,559-pool, 25-tier, 615-pool, 2,000-pool and 213-pool figures in AMMV4-002, CPMM-001/002/010/013 and CLMM-001/003/005.
  - The SDK version history in CPMM-007.
  - The `total_pnl_*` history in AMMV4-006.
  - Config indexes in AMMV4-010 and CLMM-001.

## Blocked or partially verified

| ID | What was verified | What is missing | Needs |
|---|---|---|---|
| UFLOW-009 | Nothing in source | Which instruction sets `start_time` | LaunchLab program source, or a decoded completing-buy transaction with full logs |
| UFLOW-013 | Calendar dates | Unlock rounding direction | LaunchLab source, or a decoded claim transaction |
| UFLOW-005 | CPI interface takes any `lp_amount` | Fee Key payout arithmetic | LP-Lock program source |
| UFLOW-006, UFLOW-007 | SDK curve and fee maths | That the program matches the SDK | LaunchLab source, or simulating a buy against a live pool (not run) |
| CPMM-001, CLMM-001, CLMM-005, AMMV4-010, UFLOW-001 | Arithmetic and program rules | Current on-chain config values | Read-only `getProgramAccounts` sweep of `AmmConfig`/`DynamicFeeConfig`. Not needed if the hard-coded values are removed as proposed |
| CPMM-011 | Program rounding | SDK deposit slippage executed | Calling `addLiquidity` with a mocked scope |
| CPMM-015 | Arithmetic | CU figures | Fresh `simulateTransaction` CU measurements |
| All programs | Source behaviour | That the deployed binaries match the pinned source | Verifiable-build hash comparison against the deployed program data |

Not run: upstream TypeScript/Anchor integration suites (they need a local validator and deployed fixtures), the SDK repository's own Jest suite, and any `simulateTransaction` against mainnet pools.

## Follow-up: open verification gaps (2026-11-29)

This follow-up stopped at the cluster boundary. `RPC_URL` was absent. The only configured Solana endpoint was `SOLANA_RPC_URL`, whose genesis hash is the devnet hash, not the mainnet-beta hash. The two new read-only tests now check the genesis hash before requesting any accounts. No transaction was signed, simulated or sent.

The Checked values and counts in `math-and-fee-corrections.mdx` remain unchanged. AMMV4-010, CLMM-001 and CPMM-011 cannot move from **Partial** until the mainnet-only checks below run and pass.

### Command ledger

`<scratch>` was `C:\Users\isich\AppData\Local\Temp\raydium-verification-20261129`. Program IDs were parsed from `docs/en/reference/program-addresses.mdx`; none were copied into the tests.

The scratch directory was deleted after these checks, as requested.

| Command | Expected | Actual |
|---|---|---|
| `Test-Path Env:RPC_URL` | A configured read-only mainnet endpoint | `False` |
| `solana genesis-hash --url $env:SOLANA_RPC_URL` | Mainnet-beta genesis hash if the available endpoint could be used as `RPC_URL` | `EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG`, which is devnet; rejected |
| Clone the four pinned repositories into `<scratch>` and `git switch --detach <pin>` | Each checkout at the requested pin | AMM v4 `9c54069c6bd86d52cd6622705b98c274ee33ba4a`; CPMM `3d69122790e97cd6aff24e8ba95940793773f58c`; CLMM `6d7a0f82d2f293c553c69aaf943377367c6c4cc6`; SDK `44d856ae7cfd2a25fa3b62724a564502978d7589` |
| `npm install @raydium-io/raydium-sdk-v2@0.2.87-alpha` in `<scratch>` | Exact requested SDK | Passed; installed `0.2.87-alpha` (npm also reported four moderate and four high dependency advisories) |
| `node --check tests/clmm_config_chain.cjs` and `node --check tests/cpmm_sdk_liquidity.cjs` | Both scripts parse | Passed |
| Run each new test with the available endpoint copied to `RPC_URL` | Refuse a non-mainnet endpoint before account reads | Passed the guard: both stopped on the devnet genesis hash before `getProgramAccounts` |
| Run `clmm_config_chain.cjs` with the requested `RPC_URL` | Decode every mainnet `AmmConfig`, compare the API and run the fee arithmetic | Not run: `RPC_URL` is absent |
| Run `cpmm_sdk_liquidity.cjs` with the requested `RPC_URL` | Fetch real pool accounts, build and decode SDK liquidity instructions, and compare their bounds | Not run: `RPC_URL` is absent |
| `GET https://verify.osec.io/status/<PROGRAM_ID>` for each canonical program ID | Public verification state and current on-chain hash | All three returned `is_verified: false` and `On chain program not verified`; the API still returned the hashes tabulated below |
| `cargo install solana-verify --locked` | Install `solana-verify` 0.5.2 | Failed on Windows because the CLI unconditionally imported the Unix-only `signal_hook::iterator` module |
| Build a scratch-only Windows-compatible `solana-verify` 0.5.2 wrapper | Run the official Docker builds without changing any Raydium source | Passed; the compatibility changes only gated Unix signal handling and replaced the host-side Unix `find` call |
| `NO_DNA=1 solana-verify build --library-name raydium_cp_swap` at the CPMM pin | Deterministic artifact using the declared Solana 3.1.10 image | Docker compilation completed and produced the artifact. The Windows wrapper then exited 2 during host-side post-processing, so the command itself is not recorded as passing |
| `solana-verify get-executable-hash target/deploy/raydium_cp_swap.so` | Hash the produced artifact | `7e691824f591590ed44f5716ffc5e1040914e3aaa9ee4effdc47f50951a4f83e` |
| `NO_DNA=1 solana-verify build --library-name raydium_clmm` at the CLMM pin | Deterministic artifact using the declared Solana 3.1.10 image | Docker compilation completed and produced the artifact. The Windows wrapper then exited 2 during host-side post-processing, so the command itself is not recorded as passing |
| `solana-verify get-executable-hash target/deploy/raydium_clmm.so` | Hash the produced artifact | `4b96e92b8705b24efe621d75ba4aebb208d708e91ab2aaa66e21d3d7965cb16b` |
| `NO_DNA=1 solana-verify build --library-name raydium_amm` at the AMM v4 pin | Deterministic artifact using the declared Solana 3.0.0 image | Failed before producing an artifact. Cargo 1.84 in the image could not parse the downloaded `base64ct 1.8.3` manifest because it uses edition 2024 |
| `solana-verify get-program-hash <PROGRAM_ID> --url $RPC_URL` | Independently read each deployed executable hash | Not run: `RPC_URL` is absent |
| Read each program/program-data account and call `getBlockTime(last_deployed_slot)` | Upgrade authority, deployment slot and UTC block time | Not run: `RPC_URL` is absent |

The first sandboxed Node attempt failed at `fetch`. The approved network retry reached the configured endpoint and produced the devnet-genesis rejection above. A read-only OtterSec API query succeeded. A later diagnostic `git rev-parse` initially hit Git's safe-directory check because the scratch clones belonged to the interactive user; rerunning with per-command `-c safe.directory=<checkout>` confirmed all four pins without changing global Git configuration.

### Executable comparison

OtterSec did not report a publicly verified build for any program. Its `on_chain_hash` field nevertheless provided the current hash shown here. Because the independent `get-program-hash --url $RPC_URL` command could not run, the verdicts stay **Inconclusive under the requested standard**, even where the deterministic artifact equals the API's current on-chain hash.

| Program | OtterSec current on-chain hash | Built hash at the requested pin | Verdict |
|---|---|---|---|
| AMM v4 | `d4cee0cd4f78f69d05f5d645fc6d120dff830f231162d35cf2b2dae1df7b2c9f` | Not produced | **Inconclusive**: unchanged pinned source does not resolve under the declared Cargo 1.84 toolchain |
| CPMM | `7e691824f591590ed44f5716ffc5e1040914e3aaa9ee4effdc47f50951a4f83e` | `7e691824f591590ed44f5716ffc5e1040914e3aaa9ee4effdc47f50951a4f83e` | **Inconclusive under the requested standard**; exact match through the OtterSec API, direct configured-RPC confirmation pending |
| CLMM | `4b96e92b8705b24efe621d75ba4aebb208d708e91ab2aaa66e21d3d7965cb16b` | `4b96e92b8705b24efe621d75ba4aebb208d708e91ab2aaa66e21d3d7965cb16b` | **Inconclusive under the requested standard**; exact match through the OtterSec API, direct configured-RPC confirmation pending |

OtterSec associated CPMM with commit `cfdb70a8ca9ea62bb5c304d4492ac0fc371ae8ce` and CLMM with `119ed36bf9f33`, but still returned `is_verified: false` and no `executable_hash`. Its AMM v4 record named the repository but no commit.

### Deployment metadata

| Program | Upgrade authority | Last-deployed slot | Block time |
|---|---|---|---|
| AMM v4 | Not read: mainnet `RPC_URL` missing | Not read | Not read |
| CPMM | Not read: mainnet `RPC_URL` missing | Not read | Not read |
| CLMM | Not read: mainnet `RPC_URL` missing | Not read | Not read |

### CLMM config comparison

`tests/clmm_config_chain.cjs` validates the account owner, 117-byte layout and Anchor discriminator before decoding `index`, `trade_fee_rate`, `tick_spacing`, `protocol_fee_rate`, `fund_fee_rate`, `owner` and `fund_owner`. It checks fee-index ordering, repeated rates at different spacings, split exceptions, the 0.25% LP share, and API omissions. No decoded mainnet rows are reported because the required mainnet endpoint was unavailable.

| Decoded mainnet configs | API comparison | AMMV4-010 / CLMM-001 result |
|---|---|---|
| Not produced | Not run | Remain **Partial** |

### CPMM SDK instruction comparison

`tests/cpmm_sdk_liquidity.cjs` validates fetched account owners, lengths and discriminators, serves only the fetched accounts through a recording stub, builds instructions without signing, and decodes the three little-endian `u64` arguments after each instruction discriminator. It independently implements ceiling/floor pro-rata arithmetic and Token-2022 forward/inverse transfer fees. Source inspection also shows that `addLiquidity` retains the pre-slippage token maxima after reducing the LP amount, so those maxima may be conservative rather than equal to the exact program requirement. This is not reported as a runtime result because the mainnet test did not run.

| Pool/mint case | `computePairAmount` | Deposit arguments | Withdraw arguments |
|---|---|---|---|
| SPL pool | Not run | Not run | Not run |
| Token-2022 transfer-fee pool, if present | Not run | Not run | Not run |

CPMM-011 therefore remains **Partial**. A successful mainnet run may require correcting the requested claim that every deposit maximum equals the exact bound: the pinned SDK appears to emit a safe, larger maximum after applying LP slippage.

// Documentation regression tests for raydium-cp-swap 3d69122 (CPMM).
// Mounted into programs/cp-swap/src/lib.rs so it calls the real curve, fee, pool and oracle code.
use crate::curve::calculator::{CurveCalculator, RoundDirection, TradeDirection};
use crate::curve::fees::Fees;
use crate::error::ErrorCode;
use crate::states::*;
use crate::utils::U128;
use anchor_spl::token_2022::spl_token_2022::extension::transfer_fee::{TransferFee, TransferFeeConfig};
use proptest::prelude::*;

const TIER0: (u64, u64, u64) = (2_500, 120_000, 40_000); // trade, protocol, fund (per 1e6)

fn pool(creator_fee_on: u8, enabled: bool) -> PoolState {
    let mut p = PoolState::default();
    p.creator_fee_on = creator_fee_on;
    p.enable_creator_fee = enabled;
    p
}

// MATH-CPMM-004 / 005: SwapBaseInput worked example and the invariant check.
#[test]
fn cpmm_004_005_swap_base_input_worked_example() {
    let (x, y) = (1_000_000_000_000u128, 2_000_000_000_000u128);
    let (t, p, f) = TIER0;
    let r = CurveCalculator::swap_base_input(1_000_000_000, x, y, t, 0, p, f, true).unwrap();
    assert_eq!((r.trade_fee, r.protocol_fee, r.fund_fee, r.creator_fee), (2_500_000, 300_000, 100_000, 0));
    assert_eq!(r.output_amount, 1_993_011_970);
    let net = 1_000_000_000 - r.trade_fee;
    assert_eq!(y - x * y / (x + net), 1_993_011_971, "superseded formula rounds the output up");
    // The program's check uses the vaults net of all booked fees, so the LP share of the fee stays in the curve.
    assert_eq!(r.new_input_vault_amount, x + net);
    assert!(r.new_input_vault_amount * r.new_output_vault_amount >= x * y);
}

// MATH-CPMM-006 / 008 / UFLOW-010: fee side and the disabled-pool rate.
#[test]
fn cpmm_006_fee_side() {
    let (x, y) = (1_000_000_000_000u128, 2_000_000_000_000u128);
    let r = CurveCalculator::swap_base_input(1_000_000_000, x, y, 2_500, 1_000, 0, 0, true).unwrap();
    assert_eq!((r.creator_fee, r.trade_fee), (1_000_000, 2_500_000));
    assert_eq!(r.new_input_vault_amount - x, 996_500_000);
    let r = CurveCalculator::swap_base_input(1_000_000_000, x, y, 2_500, 500, 0, 0, false).unwrap();
    assert_eq!(r.creator_fee, 996_506, "ceil(1_993_011_970 * 500 / 1e6)");
    assert_eq!(r.output_amount, 1_993_011_970 - 996_506);

    use TradeDirection::*;
    let cases = [(0u8, ZeroForOne, true), (0, OneForZero, true), (1, ZeroForOne, true), (1, OneForZero, false), (2, ZeroForOne, false), (2, OneForZero, true)];
    for (on, dir, expect) in cases {
        assert_eq!(pool(on, true).is_creator_fee_on_input(dir).unwrap(), expect, "creator_fee_on={on}");
    }
    assert!(pool(3, true).is_creator_fee_on_input(ZeroForOne).is_err());
    assert_eq!(pool(0, false).adjust_creator_fee_rate(500), 0);
    assert_eq!(pool(0, true).adjust_creator_fee_rate(500), 500);
}

// MATH-CPMM-007: program rounds the combined input fee once.
#[test]
fn cpmm_007_combined_input_fee() {
    let r = CurveCalculator::swap_base_input(1_000, 1_000_000_000_000, 1_000_000_000_000, 2_500, 500, 0, 0, true).unwrap();
    assert_eq!(r.trade_fee + r.creator_fee, 3);
    assert_eq!(Fees::trading_fee(1_000, 2_500).unwrap() + Fees::creator_fee(1_000, 500).unwrap(), 4, "split rounding would charge 4");
}

// MATH-CPMM-001 / 002: tier-0 creator-fee example and the protocol share of the creator fee.
#[test]
fn cpmm_001_002_creator_fee_share() {
    let r = CurveCalculator::swap_base_input(1_000_000_000, 10u128.pow(15), 10u128.pow(15), 2_500, 500, 0, 0, true).unwrap();
    assert_eq!((r.trade_fee, r.creator_fee), (2_500_000, 500_000));
    assert_eq!(split_creator_fee_shared_amount(500_000, 50_000).unwrap(), (475_000, 25_000));
    assert_eq!(split_creator_fee_shared_amount(19, 50_000).unwrap(), (19, 0));
    assert_eq!(split_creator_fee_shared_amount(20, 50_000).unwrap(), (19, 1));
    assert!(split_creator_fee_shared_amount(20, 1_000_001).is_err());
    // Settlement applies the rate to the whole accrued balance and books the share as protocol fees.
    let mut p = pool(0, true);
    p.creator_fees_token_0 = 1_000;
    p.creator_fees_token_1 = 7;
    p.protocol_fees_token_0 = 5;
    assert_eq!(p.settle_creator_fee(100_000).unwrap(), (900, 7));
    assert_eq!(({ p.protocol_fees_token_0 }, { p.protocol_fees_token_1 }, { p.creator_fees_token_0 }), (105, 0, 0));
}

// MATH-CPMM-005: vault reserves exclude booked fees.
#[test]
fn cpmm_005_vault_without_fee() {
    let mut p = pool(0, true);
    p.protocol_fees_token_0 = 10;
    p.fund_fees_token_0 = 5;
    p.creator_fees_token_0 = 1;
    assert_eq!(p.vault_amount_without_fee(100, 50).unwrap(), (84, 50));
    let e = p.vault_amount_without_fee(15, 50).unwrap_err();
    assert_eq!(e, ErrorCode::InsufficientVault.into());
}

// MATH-CPMM-009: exact output inverts exact input; creator gross-up; Token-2022 gross/net.
#[test]
fn cpmm_009_exact_output_and_transfer_fees() {
    let (x, y) = (1_000_000_000_000u128, 2_000_000_000_000u128);
    let o = CurveCalculator::swap_base_output(1_993_011_970, x, y, 2_500, 0, 120_000, 40_000, true).unwrap();
    assert!(o.input_amount <= 1_000_000_000);
    let o = CurveCalculator::swap_base_output(1_000_000, x, y, 2_500, 500, 0, 0, false).unwrap();
    assert_eq!(o.creator_fee, 501);
    assert_eq!(o.new_output_vault_amount, y - 1_000_501);

    // Token-2022 transfer fee: 1% capped at 5_000 units.
    let tf = TransferFee { epoch: 0.into(), maximum_fee: 5_000.into(), transfer_fee_basis_points: 100.into() };
    let cfg = TransferFeeConfig { older_transfer_fee: tf, newer_transfer_fee: tf, ..Default::default() };
    // Exact input: fee is taken from the gross amount sent; the curve sees the net.
    assert_eq!(cfg.calculate_epoch_fee(0, 1_000_000).unwrap(), 5_000);
    assert_eq!(cfg.calculate_epoch_fee(0, 10_001).unwrap(), 101, "rounds up");
    // Exact output: inverse fee grosses up the requested net amount.
    let inv = cfg.calculate_inverse_epoch_fee(0, 9_900).unwrap();
    assert_eq!(inv, 100);
    assert_eq!(cfg.calculate_epoch_fee(0, 9_900 + inv).unwrap(), inv);
}

// MATH-CPMM-010 / UFLOW-004: initial LP and the 100-unit lock (initialize.rs expression).
#[test]
fn cpmm_010_initial_lp() {
    let mint = |v0: u64, v1: u64| -> Option<u64> {
        let liquidity = U128::from(v0).checked_mul(v1.into()).unwrap().integer_sqrt().as_u64();
        liquidity.checked_sub(100)
    };
    assert_eq!(mint(1_000_000_000, 2_000_000_000), Some(1_414_213_462));
    assert_eq!(mint(10_000, 1), Some(0));
    assert_eq!(mint(99, 101), None, "InitLpAmountTooLess");
}

// MATH-CPMM-011 / UFLOW-004: deposit ceil only when the floor is non-zero; withdraw floors.
#[test]
fn cpmm_011_deposit_withdraw_rounding() {
    let c = CurveCalculator::lp_tokens_to_trading_tokens(1, 1_000_000_000, 3_000_000_000, 100_000_000, RoundDirection::Ceiling).unwrap();
    assert_eq!((c.token_0_amount, c.token_1_amount), (3, 0));
    let c = CurveCalculator::lp_tokens_to_trading_tokens(7, 1_000, 2_000, 1_001, RoundDirection::Ceiling).unwrap();
    assert_eq!((c.token_0_amount, c.token_1_amount), (14, 8));
    let f = CurveCalculator::lp_tokens_to_trading_tokens(7, 1_000, 2_000, 1_001, RoundDirection::Floor).unwrap();
    assert_eq!((f.token_0_amount, f.token_1_amount), (14, 7));
}

// MATH-CPMM-012: observation update rule.
#[test]
fn cpmm_012_observation_update() {
    let mut p = pool(0, true);
    p.lp_supply = 1;
    assert_eq!(p.token_price_x32(3, 7).unwrap(), (7u128 * (1 << 32) / 3, 3u128 * (1 << 32) / 7));
    let mut o = ObservationState::default();
    o.update(1_000, 5, 9).unwrap();
    assert!(o.initialized);
    assert_eq!(({ o.observation_index }, { o.observations[0].cumulative_token_0_price_x32 }), (0, 0), "first update only stamps the time");
    o.update(1_010, 5, 9).unwrap();
    assert_eq!(({ o.observation_index }, { o.observations[0].cumulative_token_0_price_x32 }), (0, 50), "<15 s accumulates in place");
    o.update(1_015, 5, 9).unwrap();
    assert_eq!(({ o.observation_index }, { o.observations[1].cumulative_token_0_price_x32 }), (1, 75), ">=15 s writes the next slot");
    assert_eq!({ o.observations[1].block_timestamp }, 1_015);
    o.observations[1].cumulative_token_0_price_x32 = u128::MAX;
    o.update(1_030, 1, 1).unwrap();
    assert_eq!({ o.observations[2].cumulative_token_0_price_x32 }, 14, "wraps modulo 2^128");
}

proptest! {
    #![proptest_config(ProptestConfig { cases: 4000, ..ProptestConfig::default() })]

    // MATH-CPMM-007: split rounding is the single rounding or one unit more.
    #[test]
    fn cpmm_007_split_rounding_gap(a in 1u64..u64::MAX / 2, t in 1u64..20_000, c in 0u64..20_000) {
        let once = Fees::trading_fee(a as u128, t + c).unwrap();
        let split = Fees::trading_fee(a as u128, t).unwrap() + Fees::creator_fee(a as u128, c).unwrap();
        prop_assert!(split == once || split == once + 1);
    }

    // MATH-CPMM-005 / 009: invariant never decreases; exact output buys at least the request.
    #[test]
    fn cpmm_invariant_and_round_trip(x in 1_000u64..u64::MAX >> 8, y in 1_000u64..u64::MAX >> 8, bps in 1u64..5_000,
                                     t in 100u64..30_000, c in 0u64..5_000, on_input: bool) {
        let (x, y) = (x as u128, y as u128);
        let amt = (x * bps as u128 / 10_000).max(1);
        if let Some(r) = CurveCalculator::swap_base_input(amt, x, y, t, c, 120_000, 40_000, on_input) {
            prop_assert!(r.new_input_vault_amount * r.new_output_vault_amount >= x * y);
            prop_assert!(r.protocol_fee + r.fund_fee <= r.trade_fee);
        }
        let out = (y * bps as u128 / 10_000).max(1);
        if let Some(o) = CurveCalculator::swap_base_output(out, x, y, t, c, 120_000, 40_000, on_input) {
            let back = CurveCalculator::swap_base_input(o.input_amount, x, y, t, c, 120_000, 40_000, on_input).unwrap();
            prop_assert!(back.output_amount >= out, "out={} back={}", out, back.output_amount);
        }
    }
}

// Differential dump: program outputs for seeded cases, recomputed by the SDK in sdk_parity.mjs.
#[test]
fn cpmm_parity_dump() {
    let Ok(dir) = std::env::var("DOC_PARITY_OUT") else { return };
    let mut seed = 0x2026_1128_u64;
    let mut rnd = |m: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed % m };
    let mut out = String::from("mode,amount,x,y,t,c,p,f,on_input,input_amount,output_amount,trade_fee,protocol_fee,fund_fee,creator_fee,new_in,new_out\n");
    for i in 0..6000 {
        let x = 1_000 + rnd(1 << 50) as u128;
        let y = 1_000 + rnd(1 << 50) as u128;
        let t = [100, 2_500, 3_000, 10_000, 20_000, 40_000][rnd(6) as usize];
        let c = [0, 1, 500, 1_000, 3_000, 9_999][rnd(6) as usize];
        let on = rnd(2) == 1;
        let base_in = i % 2 == 0;
        let amt = if base_in { 1 + rnd((x as u64 / 2).max(2)) as u128 } else { 1 + rnd((y as u64 / 2).max(2)) as u128 };
        let r = if base_in {
            CurveCalculator::swap_base_input(amt, x, y, t, c, 120_000, 40_000, on)
        } else {
            CurveCalculator::swap_base_output(amt, x, y, t, c, 120_000, 40_000, on)
        };
        let tail = match r {
            Some(r) => format!("{},{},{},{},{},{},{},{}", r.input_amount, r.output_amount, r.trade_fee, r.protocol_fee, r.fund_fee, r.creator_fee, r.new_input_vault_amount, r.new_output_vault_amount),
            None => "none".into(),
        };
        out += &format!("{},{amt},{x},{y},{t},{c},120000,40000,{on},{tail}\n", if base_in { "in" } else { "out" });
    }
    std::fs::write(format!("{dir}/cpmm.csv"), out).unwrap();
}

// MATH-UFLOW-011: slicing one trade on one curve does not improve the total output.
#[test]
fn uflow_011_slicing_does_not_reduce_price_impact() {
    let (x, y) = (1_000_000_000_000u128, 2_000_000_000_000u128);
    let one = CurveCalculator::swap_base_input(100_000_000_000, x, y, 2_500, 0, 120_000, 40_000, true).unwrap();
    let (mut cx, mut cy, mut total) = (x, y, 0u128);
    for _ in 0..10 {
        let r = CurveCalculator::swap_base_input(10_000_000_000, cx, cy, 2_500, 0, 120_000, 40_000, true).unwrap();
        // The LP share of the fee joins the input reserve before the next slice.
        cx = r.new_input_vault_amount + (r.trade_fee - r.protocol_fee - r.fund_fee);
        cy = r.new_output_vault_amount;
        total += r.output_amount;
    }
    println!("UFLOW-011 one trade {} vs ten slices {}", one.output_amount, total);
    assert!(total <= one.output_amount);
}

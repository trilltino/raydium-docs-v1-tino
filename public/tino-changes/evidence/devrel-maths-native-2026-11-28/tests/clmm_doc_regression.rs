// Documentation regression tests for raydium-clmm 6d7a0f82 (CLMM).
// Mounted as a child of programs/amm/src/instructions/swap.rs so it can call the real
// SwapState::spilt_fees and the private SwapState::compute_dynamic_fee_rate.
use super::*;
use crate::libraries::tick_array_bit_map::max_tick_in_tickarray_bitmap;
use crate::libraries::tick_math::{get_sqrt_price_at_tick, MAX_TICK};
use crate::states::pool_fee::tick_spacing_index_from_tick;
use proptest::prelude::*;

const Q64: u128 = 1u128 << 64;

fn swap_state(liquidity: u128, dyn_info: Option<DynamicFeeInfo>, tick_spacing: u16, base: u32) -> SwapState {
    SwapState {
        amount_specified_remaining: 0,
        amount_calculated: 0,
        sqrt_price_x64: Q64,
        tick: 0,
        fee_growth_global_x64: 0,
        lp_fee: 0,
        protocol_fee: 0,
        fund_fee: 0,
        liquidity,
        sqrt_price_next_x64: 0,
        tick_next: 0,
        tick_spacing,
        base_fee_rate: base,
        tick_spacing_index: 0,
        dynamic_fee_info: dyn_info,
    }
}

fn dyn_info(va: u32, dfc: u32) -> DynamicFeeInfo {
    let mut d = DynamicFeeInfo::default();
    d.filter_period = 30;
    d.decay_period = 900;
    d.reduction_factor = 5_000;
    d.dynamic_fee_control = dfc;
    d.max_volatility_accumulator = 200_000;
    d.volatility_accumulator = va;
    d
}

// MATH-CLMM-002: step fee on every branch.
#[test]
fn clmm_002_compute_swap_branches() {
    let sp0 = get_sqrt_price_at_tick(0).unwrap();
    assert_eq!(sp0, Q64);
    let sp_m60 = get_sqrt_price_at_tick(-60).unwrap();
    // Worked example: L = 1_000_000 raw, 1_000 token0 in, fee 500, fee on input, partial step.
    let s = swap_math::compute_swap(sp0, sp_m60, 1_000_000, 1_000, 500, true, true, true).unwrap();
    assert_eq!((s.amount_in, s.fee_amount, s.amount_out), (999, 1, 998));
    assert!(s.sqrt_price_next_x64 > sp_m60);
    assert_eq!(liquidity_math::get_delta_amount_0_unsigned(sp_m60, sp0, 1_000_000, true).unwrap(), 3_005);
    // With L = 1e6 * 2^64 one unit cannot move the price by one Q64 step: everything becomes fee.
    let s = swap_math::compute_swap(sp0, sp_m60, 1_000_000 * Q64, 1_000, 500, true, true, true).unwrap();
    assert_eq!((s.amount_in, s.amount_out, s.fee_amount), (0, 0, 1_000));
    // Full step, fee on input: fee = ceil(amount_in * f / (1e6 - f)).
    let sp_m6000 = get_sqrt_price_at_tick(-6_000).unwrap();
    let s = swap_math::compute_swap(sp0, sp_m6000, 1_000_000_000, 1_000_000_000_000, 2_500, true, true, true).unwrap();
    assert_eq!(s.sqrt_price_next_x64, sp_m6000);
    assert_eq!(s.fee_amount as u128, (s.amount_in as u128 * 2_500).div_ceil(997_500));
    // Exact input, fee on output, partial step: the whole remainder is the input.
    let s = swap_math::compute_swap(sp0, sp_m60, 1_000_000_000_000, 1_000_000, 2_500, true, true, false).unwrap();
    assert_eq!(s.amount_in, 1_000_000);
    // Exact output, fee on input.
    let s = swap_math::compute_swap(sp0, sp_m60, 1_000_000_000_000, 1_000_000, 2_500, false, true, true).unwrap();
    assert_eq!(s.fee_amount as u128, (s.amount_in as u128 * 2_500).div_ceil(997_500));
    // Exact output, fee on output: the net output equals the request.
    let s = swap_math::compute_swap(sp0, sp_m60, 1_000_000_000_000, 1_000_000, 2_500, false, true, false).unwrap();
    assert_eq!(s.amount_out, 1_000_000);
    println!("CLMM-002 full-step and exact-output fees verified");
}

// MATH-CLMM-003: fee split and zero active liquidity.
#[test]
fn clmm_003_split_fees() {
    let mut st = swap_state(1_000_000_000, None, 60, 2_500);
    st.spilt_fees(1_001, 120_000, 40_000).unwrap();
    assert_eq!((st.protocol_fee, st.fund_fee, st.lp_fee), (120, 40, 841));
    assert_eq!(st.fee_growth_global_x64, U128::from(841u64).mul_div_floor(U128::from(Q64), U128::from(1_000_000_000u64)).unwrap().as_u128());
    let mut st = swap_state(0, None, 60, 2_500);
    st.spilt_fees(1_001, 120_000, 40_000).unwrap();
    assert_eq!((st.protocol_fee, st.fund_fee, st.lp_fee, st.fee_growth_global_x64), (961, 40, 0, 0));
    // Token0Only / Token1Only: the fee token does not follow the swap direction.
    let mut p = PoolState::default();
    for (on, z, input, tok0) in [(0u8, true, true, true), (0, false, true, false), (1, true, true, true), (1, false, false, true), (2, true, false, false), (2, false, true, false)] {
        p.set_fee_on(on).unwrap();
        assert_eq!((p.is_fee_on_input(z), p.is_fee_on_token0(z)), (input, tok0), "fee_on={on} zero_for_one={z}");
    }
    assert!(p.set_fee_on(3).is_err());
}

// MATH-CLMM-007: dynamic surcharge, clamps, reference update and tick-spacing index.
#[test]
fn clmm_007_dynamic_fee() {
    for (va, ts, e) in [(0u32, 60u16, 0u32), (10_000, 60, 63), (200_000, 60, 24_999), (35_000, 1, 1), (1, 1, 1)] {
        assert_eq!(SwapState::compute_dynamic_fee_rate(&dyn_info(va, 1_736), ts).unwrap(), e, "va={va} ts={ts}");
    }
    let mut big = dyn_info(500_000, 99_999);
    big.max_volatility_accumulator = 500_000;
    assert_eq!(SwapState::compute_dynamic_fee_rate(&big, 60).unwrap(), 100_000);
    // Total = base + surcharge, clamped again at 100_000.
    assert_eq!(swap_state(1, Some(big), 60, 2_500).get_total_fee_rate().unwrap(), 100_000);
    assert_eq!(swap_state(1, Some(dyn_info(10_000, 1_736)), 60, 2_500).get_total_fee_rate().unwrap(), 2_563);
    assert_eq!(swap_state(1, None, 60, 2_500).get_total_fee_rate().unwrap(), 2_500);

    for (dt, branch) in [(29u64, 0), (30, 1), (31, 1), (899, 1), (900, 2), (901, 2)] {
        let mut d = dyn_info(123_457, 1_736);
        d.volatility_reference = 40_000;
        d.tick_spacing_index_reference = -3;
        d.last_update_timestamp = 1_000;
        d.update_reference(-5, 1_000 + dt).unwrap();
        let got = match (d.tick_spacing_index_reference, d.volatility_reference) {
            (-3, 40_000) => 0,
            (-5, 61_728) => 1,
            (-5, 0) => 2,
            other => panic!("unexpected {other:?}"),
        };
        assert_eq!(got, branch, "dt={dt}");
    }
    for (t, s, e) in [(-1, 60u16, -1), (-60, 60, -1), (-61, 60, -2), (59, 60, 0), (-120, 60, -2), (-121, 60, -3)] {
        assert_eq!(tick_spacing_index_from_tick(t, s), e, "tick={t}");
    }
}

// MATH-CLMM-005: dynamic-fee parameter ranges.
#[test]
fn clmm_005_dynamic_fee_param_bounds() {
    let ok = |ts, fp, dp, rf, dfc, mva| DynamicFeeInfo::validate_params(ts, fp, dp, rf, dfc, mva);
    assert!(ok(60, 30, 900, 5_000, 1_736, 200_000));
    assert!(!ok(60, 0, 900, 5_000, 1_736, 200_000), "filter_period > 0");
    assert!(!ok(60, 30, 30, 5_000, 1_736, 200_000), "decay > filter");
    assert!(!ok(60, 30, 900, 0, 1_736, 200_000) && !ok(60, 30, 900, 10_000, 1_736, 200_000), "rf in 1..9_999");
    assert!(ok(60, 30, 900, 9_999, 99_999, 200_000) && !ok(60, 30, 900, 5_000, 100_000, 200_000), "dfc in 1..99_999");
    assert!(!ok(60, 30, 900, 5_000, 0, 200_000));
    assert!(ok(1, 30, 900, 5_000, 1, u32::MAX) && !ok(2, 30, 900, 5_000, 1, u32::MAX), "mva * ts <= u32::MAX");
}

// MATH-CLMM-006: limit-order settlement holds back one unit on inexact division and repays it on full settle.
#[test]
fn clmm_006_limit_order_settlement() {
    let mut order = LimitOrderState::default();
    order.initialize(Pubkey::default(), Pubkey::default(), 0, true, 1_000, 0, 0);
    let mut tick = TickState::default();
    tick.order_phase = 1;
    tick.unfilled_ratio_x64 = Q64 / 3;
    let paid1 = order.settle_filled_order(&tick).unwrap();
    assert_eq!(({ order.filled_amount }, paid1), (1_000 - 333, TickState::get_limit_order_output(666, 0, true).unwrap()));
    tick.order_phase = 2;
    let paid2 = order.settle_filled_order(&tick).unwrap();
    assert_eq!(paid1 + paid2, TickState::get_limit_order_output(1_000, 0, true).unwrap(), "held-back unit repaid");
    let mut o2 = LimitOrderState::default();
    o2.initialize(Pubkey::default(), Pubkey::default(), 0, true, 1_000, 0, 0);
    let mut t2 = TickState::default();
    t2.order_phase = 1;
    t2.unfilled_ratio_x64 = Q64 / 2;
    assert_eq!(o2.settle_filled_order(&t2).unwrap(), 500, "exact division: no hold-back");
    let mut o3 = LimitOrderState::default();
    o3.initialize(Pubkey::default(), Pubkey::default(), 0, true, 1_000, 5, 0);
    let mut t3 = TickState::default();
    t3.order_phase = 5;
    assert_eq!(o3.settle_filled_order(&t3).unwrap(), 0, "same phase: nothing filled");
    t3.order_phase = 3;
    assert!(o3.settle_filled_order(&t3).is_err(), "tick phase behind order is rejected");
}

// MATH-CLMM-010: default bitmap reach.
#[test]
fn clmm_010_default_bitmap() {
    assert!(max_tick_in_tickarray_bitmap(15) >= MAX_TICK);
    assert!(max_tick_in_tickarray_bitmap(14) < MAX_TICK);
}

// MATH-CLMM-001: tick-spacing price steps.
#[test]
fn clmm_001_price_steps() {
    for (ts, pct) in [(1, "0.01"), (10, "0.10"), (60, "0.60"), (120, "1.21")] {
        let sp = get_sqrt_price_at_tick(ts).unwrap() as f64 / Q64 as f64;
        assert_eq!(format!("{:.2}", (sp * sp - 1.0) * 100.0), pct, "spacing {ts}");
    }
}

proptest! {
    #![proptest_config(ProptestConfig { cases: 3000, ..ProptestConfig::default() })]

    // MATH-CLMM-002: input rounds up, output rounds down; fee never negative; remaining never exceeded.
    #[test]
    fn clmm_002_step_bounds(tick in -20_000i32..20_000, dt in 1i32..5_000, liq in 1_000u128..(1u128 << 80),
                            amt in 1u64..(1u64 << 50), fee in 0u32..100_000, base_input: bool, fee_on_input: bool) {
        let zero_for_one = true;
        let sp = get_sqrt_price_at_tick(tick).unwrap();
        let tgt = get_sqrt_price_at_tick(tick - dt).unwrap();
        if let Ok(s) = swap_math::compute_swap(sp, tgt, liq, amt, fee, base_input, zero_for_one, fee_on_input) {
            prop_assert!(s.sqrt_price_next_x64 <= sp && s.sqrt_price_next_x64 >= tgt);
            if base_input {
                let spent = s.amount_in as u128 + if fee_on_input { s.fee_amount as u128 } else { 0 };
                prop_assert!(spent <= amt as u128, "spent={} amt={}", spent, amt);
            } else {
                prop_assert!(s.amount_out <= amt);
            }
            if s.sqrt_price_next_x64 == tgt {
                if let Ok(need_in) = liquidity_math::get_delta_amount_0_unsigned(tgt, sp, liq, true) {
                    prop_assert_eq!(s.amount_in, need_in, "full step: input is the rounded-up delta");
                }
            }
            if let Ok(max_out) = liquidity_math::get_delta_amount_1_unsigned(s.sqrt_price_next_x64, sp, liq, false) {
                let gross = s.amount_out as u128 + if fee_on_input { 0 } else { s.fee_amount as u128 };
                prop_assert!(gross <= max_out as u128, "output rounds down: gross={} max={}", gross, max_out);
            }
        }
    }
}

// Differential dump: program outputs for seeded cases, recomputed by the SDK in sdk_parity.mjs.
#[test]
fn clmm_parity_dump() {
    let Ok(dir) = std::env::var("DOC_PARITY_OUT") else { return };
    let mut seed = 0x2026_1128_u64;
    let mut rnd = |m: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed % m };
    let mut out = String::from("sp,tgt,liq,amt,fee,base_input,zero_for_one,fee_on_input,sp_next,amount_in,amount_out,fee_amount\n");
    for _ in 0..6000 {
        let tick = rnd(80_000) as i32 - 40_000;
        let z = rnd(2) == 1;
        let dt = 1 + rnd(3_000) as i32;
        let sp = get_sqrt_price_at_tick(tick).unwrap();
        let tgt = get_sqrt_price_at_tick(if z { tick - dt } else { tick + dt }).unwrap();
        let liq = 1 + (rnd(1 << 40) as u128) * (1 + rnd(1 << 30) as u128);
        let amt = 1 + rnd(1 << 52);
        let fee = [0, 100, 500, 2_500, 10_000, 99_999][rnd(6) as usize];
        let (bi, foi) = (rnd(2) == 1, rnd(2) == 1);
        let tail = match swap_math::compute_swap(sp, tgt, liq, amt, fee, bi, z, foi) {
            Ok(s) => format!("{},{},{},{}", s.sqrt_price_next_x64, s.amount_in, s.amount_out, s.fee_amount),
            Err(_) => "err".into(),
        };
        out += &format!("{sp},{tgt},{liq},{amt},{fee},{bi},{z},{foi},{tail}\n");
    }
    std::fs::write(format!("{dir}/clmm_step.csv"), out).unwrap();
    let mut out = String::from("va,ts,dfc,rate\n");
    for _ in 0..3000 {
        let ts = [1u16, 10, 60, 120][rnd(4) as usize];
        let va = rnd(u32::MAX as u64 / ts as u64) as u32;
        let dfc = 1 + rnd(99_998) as u32;
        let rate = SwapState::compute_dynamic_fee_rate(&dyn_info(va, dfc), ts).unwrap();
        out += &format!("{va},{ts},{dfc},{rate}\n");
    }
    std::fs::write(format!("{dir}/clmm_dynfee.csv"), out).unwrap();
}

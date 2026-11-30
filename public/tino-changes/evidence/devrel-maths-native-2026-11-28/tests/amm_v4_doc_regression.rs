// Documentation regression tests for raydium-amm 9c54069c (AMM v4).
// Mounted into program/src/processor.rs as a child test module so it calls the
// real Processor::calc_take_pnl, Calculator and Invariant* code paths.
use super::*;
use proptest::prelude::*;

const DEC6: u8 = 6;

fn amm_with(coin_dec: u8, pc_dec: u8) -> AmmInfo {
    let mut amm = AmmInfo::default();
    amm.initialize(0, 0, coin_dec, pc_dec, 1, 1).unwrap();
    amm
}

fn swap_fee(amm: &AmmInfo, amount_in: u64) -> u64 {
    // Same expression as process_swap_base_in.
    U128::from(amount_in)
        .checked_mul(amm.fees.swap_fee_numerator.into())
        .unwrap()
        .checked_ceil_div(amm.fees.swap_fee_denominator.into())
        .unwrap()
        .as_u64()
}

fn base_in(amm: &AmmInfo, amount_in: u64, pc: u64, coin: u64, dir: SwapDirection) -> u64 {
    let net = amount_in - swap_fee(amm, amount_in);
    Calculator::swap_token_amount_base_in(net.into(), pc.into(), coin.into(), dir).as_u64()
}

fn base_out(amm: &AmmInfo, amount_out: u64, pc: u64, coin: u64, dir: SwapDirection) -> u64 {
    // Same two expressions as process_swap_base_out.
    let before = Calculator::swap_token_amount_base_out(amount_out.into(), pc.into(), coin.into(), dir);
    before
        .checked_mul(amm.fees.swap_fee_denominator.into())
        .unwrap()
        .checked_ceil_div(
            (amm.fees.swap_fee_denominator - amm.fees.swap_fee_numerator).into(),
        )
        .unwrap()
        .as_u64()
}

/// Runs the real calc_take_pnl. Returns (booked_pc, booked_coin, pc_after, coin_after, delta_x, delta_y).
fn settle(
    amm: &mut AmmInfo,
    base_pc: u64,
    base_coin: u64,
    pc: u64,
    coin: u64,
) -> Result<(u64, u64, u64, u64, u128, u128), ProgramError> {
    let mut target = TargetOrders::default();
    target.calc_pnl_x = Calculator::normalize_decimal_v2(base_pc, amm.pc_decimals, amm.sys_decimal_value).as_u128();
    target.calc_pnl_y = Calculator::normalize_decimal_v2(base_coin, amm.coin_decimals, amm.sys_decimal_value).as_u128();
    let x1 = Calculator::normalize_decimal_v2(pc, amm.pc_decimals, amm.sys_decimal_value);
    let y1 = Calculator::normalize_decimal_v2(coin, amm.coin_decimals, amm.sys_decimal_value);
    let (mut tpc, mut tcoin) = (pc, coin);
    let before_pc = amm.state_data.need_take_pnl_pc;
    let before_coin = amm.state_data.need_take_pnl_coin;
    let (dx, dy) = Processor::calc_take_pnl(&target, amm, &mut tpc, &mut tcoin, x1.as_u128().into(), y1.as_u128().into())?;
    Ok((
        amm.state_data.need_take_pnl_pc - before_pc,
        amm.state_data.need_take_pnl_coin - before_coin,
        tpc,
        tcoin,
        dx,
        dy,
    ))
}

// MATH-AMMV4-002/003/004/005: defaults, fee rounding and the worked example.
#[test]
fn ammv4_004_worked_example() {
    let mut amm = amm_with(DEC6, DEC6);
    assert_eq!((amm.fees.swap_fee_numerator, amm.fees.swap_fee_denominator), (25, 10_000));
    assert_eq!((amm.fees.trade_fee_numerator, amm.fees.trade_fee_denominator), (25, 10_000));
    assert_eq!((amm.fees.pnl_numerator, amm.fees.pnl_denominator), (12, 100));
    let (coin0, pc0) = (1_000_000_000_000u64, 2_000_000_000_000u64);
    assert_eq!(swap_fee(&amm, 1_000_000_000), 2_500_000);
    assert_eq!(swap_fee(&amm, 1), 1, "fee rounds up");
    let out = base_in(&amm, 1_000_000_000, pc0, coin0, SwapDirection::Coin2PC);
    assert_eq!(out, 1_993_011_970);
    let (coin1, pc1) = (coin0 + 1_000_000_000, pc0 - out);
    assert_eq!(pc1, 1_998_006_988_030);
    let k1 = coin1 as u128 * pc1 as u128;
    let (bpc, bcoin, pca, coina, _, _) = settle(&mut amm, pc0, coin0, pc1, coin1).unwrap();
    assert_eq!((bpc, bcoin), (299_401, 150_000));
    assert_eq!((pca, coina), (pc1 - 299_401, coin1 - 150_000));
    let k_after = pca as u128 * coina as u128;
    assert!(k_after < k1 && k_after > coin0 as u128 * pc0 as u128);
    println!("AMMV4-004 out={out} k1={k1} booked=({bpc},{bcoin}) k_after={k_after}");
}

// MATH-AMMV4-001: removed share of k-growth when k quadruples at a constant price.
#[test]
fn ammv4_001_k_quadrupled() {
    let mut amm = amm_with(DEC6, DEC6);
    let (bpc, bcoin, pca, coina, _, _) =
        settle(&mut amm, 1_000_000_000_000, 1_000_000_000_000, 2_000_000_000_000, 2_000_000_000_000).unwrap();
    assert_eq!((bpc, bcoin), (120_000_000_000, 120_000_000_000), "12% of sqrt(k) growth per side");
    let (k0, k1, k2) = (1e24f64, 4e24f64, pca as f64 * coina as f64);
    let removed = (k1 - k2) / (k1 - k0);
    assert!((removed - 0.1552).abs() < 1e-9, "removed={removed}");
}

#[test]
fn ammv4_001_asymmetric_decimals() {
    for (pc_dec, coin_dec) in [(6u8, 9u8), (9, 6)] {
        let mut amm = amm_with(coin_dec, pc_dec);
        let (pc0, coin0) = (150_000 * 10u64.pow(pc_dec as u32), 1_000 * 10u64.pow(coin_dec as u32));
        let (mut pc, mut coin) = (pc0, coin0);
        for i in 0..400 {
            if i % 2 == 0 {
                let a = coin / 200;
                let o = base_in(&amm, a, pc, coin, SwapDirection::Coin2PC);
                coin += a;
                pc -= o;
            } else {
                let a = pc / 200;
                let o = base_in(&amm, a, pc, coin, SwapDirection::PC2Coin);
                pc += a;
                coin -= o;
            }
        }
        let (bpc, bcoin, ..) = settle(&mut amm, pc0, coin0, pc, coin).unwrap();
        assert!(bpc > 0 && bcoin > 0, "pc_dec={pc_dec} coin_dec={coin_dec}");
        println!("AMMV4-001 asym pc{pc_dec}/coin{coin_dec}: booked=({bpc},{bcoin})");
    }
}

#[test]
fn ammv4_001_dust_books_nothing_and_k_below_baseline_errors() {
    let mut amm = amm_with(DEC6, DEC6);
    let (pc0, coin0) = (2_000_000_000_000u64, 1_000_000_000_000u64);
    let o = base_in(&amm, 3, pc0, coin0, SwapDirection::Coin2PC);
    let (bpc, bcoin, pca, coina, dx, dy) = settle(&mut amm, pc0, coin0, pc0 - o, coin0 + 3).unwrap();
    assert_eq!((bpc, bcoin, dx, dy), (0, 0, 0, 0), "nothing booked");
    // WithdrawPnl then writes calc_pnl = (x1 - delta_x, y1 - delta_y) = current reserves.
    assert_eq!((pca, coina), (pc0 - o, coin0 + 3));
    let err = settle(&mut amm, 2_000_000, 1_000_000, 1_999_999, 1_000_000).unwrap_err();
    assert_eq!(err, AmmError::CalcPnlError.into());
}

// MATH-AMMV4-007: deposit and withdraw rounding through the real Invariant* types.
#[test]
fn ammv4_007_deposit_withdraw_rounding() {
    let (coin_r, pc_r, lp) = (1_000_000_007u64, 2_000_000_011u64, 1_414_213_562u64);
    let inv = InvariantToken { token_coin: coin_r, token_pc: pc_r };
    let pc_ceil = inv.exchange_coin_to_pc(10_000_000, RoundDirection::Ceiling).unwrap();
    let pc_floor = inv.exchange_coin_to_pc(10_000_000, RoundDirection::Floor).unwrap();
    assert_eq!((pc_ceil, pc_floor), (20_000_000, 19_999_999));
    let mint = InvariantPool { token_input: 10_000_000, token_total: coin_r }
        .exchange_token_to_pool(lp, RoundDirection::Floor)
        .unwrap();
    assert_eq!(mint, 14_142_135);
    let w = InvariantPool { token_input: 1_000_000, token_total: lp };
    assert_eq!(w.exchange_pool_to_token(coin_r, RoundDirection::Floor).unwrap(), 707_106);
}

// MATH-AMMV4-008 / 011: exact-output rounds both divisions up.
#[test]
fn ammv4_008_exact_output() {
    let amm = amm_with(DEC6, DEC6);
    assert_eq!(base_out(&amm, 1, 999_999_991, 1_000_000_007, SwapDirection::Coin2PC), 3);
    assert_eq!(base_out(&amm, 1_993_011_970, 2_000_000_000_000, 1_000_000_000_000, SwapDirection::Coin2PC), 1_000_000_000);
}

// MATH-AMMV4-009: the historical grid helper still returns Fibonacci steps.
#[test]
fn ammv4_009_fibonacci() {
    assert_eq!(Calculator::fibonacci(7), vec![0, 1, 2, 3, 5, 8, 13]);
}

proptest! {
    #![proptest_config(ProptestConfig { cases: 2000, ..ProptestConfig::default() })]

    // MATH-AMMV4-001: a consistent fee-earning history never panics or errors in settlement.
    #[test]
    fn ammv4_001_random_histories_settle(
        decs in prop::sample::select(vec![(6u8, 6u8), (6, 9), (9, 6), (5, 8), (8, 2)]),
        pc_m in 100u64..1_000_000_000, coin_m in 100u64..1_000_000_000,
        steps in prop::collection::vec((any::<bool>(), 1u64..500), 1..30),
    ) {
        let (pc_dec, coin_dec) = decs;
        let mut amm = amm_with(coin_dec, pc_dec);
        let (pc0, coin0) = (pc_m * 10u64.pow(pc_dec as u32), coin_m * 10u64.pow(coin_dec as u32));
        let (mut pc, mut coin) = (pc0, coin0);
        for (dir, bps) in steps {
            if dir {
                let a = (coin as u128 * bps as u128 / 10_000).max(1) as u64;
                let o = base_in(&amm, a, pc, coin, SwapDirection::Coin2PC);
                if o == 0 || o >= pc { continue; }
                coin += a; pc -= o;
            } else {
                let a = (pc as u128 * bps as u128 / 10_000).max(1) as u64;
                let o = base_in(&amm, a, pc, coin, SwapDirection::PC2Coin);
                if o == 0 || o >= coin { continue; }
                pc += a; coin -= o;
            }
        }
        let r = std::panic::catch_unwind(move || settle(&mut amm, pc0, coin0, pc, coin));
        prop_assert!(r.is_ok(), "panic");
        prop_assert!(r.unwrap().is_ok(), "error");
    }

    // MATH-AMMV4-008: exact-output input always buys at least the requested output on exact-input.
    #[test]
    fn ammv4_008_exact_output_round_trip(pc in 1_000u64..u32::MAX as u64, coin in 1_000u64..u32::MAX as u64, frac in 1u64..9_000) {
        let amm = amm_with(DEC6, DEC6);
        let out = (pc as u128 * frac as u128 / 10_000).max(1) as u64;
        let need = base_out(&amm, out, pc, coin, SwapDirection::Coin2PC);
        prop_assert!(base_in(&amm, need, pc, coin, SwapDirection::Coin2PC) >= out);
    }
}

// Differential dump: program exact-in and exact-out amounts, recomputed by the SDK in sdk_parity.mjs.
#[test]
fn ammv4_parity_dump() {
    let Ok(dir) = std::env::var("DOC_PARITY_OUT") else { return };
    let amm = amm_with(DEC6, DEC6);
    let mut seed = 0x2026_1128_u64;
    let mut rnd = |m: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed % m };
    let mut out = String::from("mode,amount,reserve_in,reserve_out,program\n");
    for i in 0..4000 {
        let rin = 1_000 + rnd(1 << 45);
        let rout = 1_000 + rnd(1 << 45);
        if i % 2 == 0 {
            let a = 1 + rnd(rin / 2);
            out += &format!("in,{a},{rin},{rout},{}\n", base_in(&amm, a, rout, rin, SwapDirection::Coin2PC));
        } else {
            let a = 1 + rnd(rout / 2);
            out += &format!("out,{a},{rin},{rout},{}\n", base_out(&amm, a, rout, rin, SwapDirection::Coin2PC));
        }
    }
    std::fs::write(format!("{dir}/ammv4.csv"), out).unwrap();
}

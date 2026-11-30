#!/usr/bin/env python3
"""Recompute the DevRel maths corrections with exact integer arithmetic.

Every on-chain formula below is a line-for-line port of the pinned public
program source, using Python's arbitrary-precision integers. No float is used
on any program path. Real-number (idealised) comparisons use `fractions` or a
100-digit `decimal` context and are labelled as such.

Pinned sources (all were still the upstream HEAD on 2026-11-27):
  raydium-amm      9c54069c6bd86d52cd6622705b98c274ee33ba4a  program/src/processor.rs, math.rs, state.rs
  raydium-cp-swap  3d69122790e97cd6aff24e8ba95940793773f58c  programs/cp-swap/src/curve/*.rs, states/pool.rs, ...
  raydium-clmm     6d7a0f82d2f293c553c69aaf943377367c6c4cc6  programs/amm/src/libraries/*.rs, states/*.rs, instructions/swap.rs
  raydium-sdk-V2   32a184eb0aea15ddbb485e24a1a73d3723fd94d6 (0.2.85-alpha) and 44d856ae7cfd2a25fa3b62724a564502978d7589 (0.2.87-alpha)

Nothing is read from the network. Nothing is signed or submitted.

Usage (from the repo root):
  py scripts/check-devrel-maths.py            # write the evidence file
  py scripts/check-devrel-maths.py --check    # exit 1 if any expectation fails
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from decimal import Decimal, getcontext
from fractions import Fraction
from math import isqrt
from pathlib import Path

getcontext().prec = 100

OUT = Path("public/tino-changes/evidence/devrel-maths-audit-2026-11-27/vectors.json")
U64_MAX = (1 << 64) - 1
U128_MAX = (1 << 128) - 1
Q64 = 1 << 64

RESULTS: list[dict] = []


def record(entry: str, name: str, inputs: dict, expected, actual, rule: str, note: str = "") -> None:
    RESULTS.append(
        {
            "entry": entry,
            "vector": name,
            "inputs": inputs,
            "expected": expected,
            "actual": actual,
            "pass": expected == actual,
            "rounding_rule": rule,
            "note": note,
        }
    )


def ceil_div(a: int, b: int) -> int:
    return -((-a) // b)


# ---------------------------------------------------------------------------
# AMM v4 (raydium-amm 9c54069)
# ---------------------------------------------------------------------------

def amm_sys_decimal_value(pc_dec: int, coin_dec: int) -> int:
    # state.rs L737-745: 10^max(pc_decimals, coin_decimals)
    return 10 ** max(pc_dec, coin_dec)


def amm_normalize(val: int, dec: int, sysv: int) -> int:
    # math.rs normalize_decimal_v2: val * sys / 10^dec (floor)
    return val * sysv // 10**dec


def amm_restore(val: int, dec: int, sysv: int) -> int:
    # math.rs restore_decimal: val * 10^dec / sys (floor)
    return val * 10**dec // sysv


def amm_calc_take_pnl(calc_pnl_x, calc_pnl_y, pool_pc, pool_coin, pc_dec, coin_dec, num=12, den=100):
    """processor.rs L167-281. x = pc, y = coin. Returns every intermediate."""
    sysv = amm_sys_decimal_value(pc_dec, coin_dec)
    x1 = amm_normalize(pool_pc, pc_dec, sysv)
    y1 = amm_normalize(pool_coin, coin_dec, sysv)
    out = {"sys_decimal_value": sysv, "x1": x1, "y1": y1}
    calc_pc_amount = amm_restore(calc_pnl_x, pc_dec, sysv)
    calc_coin_amount = amm_restore(calc_pnl_y, coin_dec, sysv)
    if pool_pc * pool_coin < calc_pc_amount * calc_coin_amount:
        out["error"] = "CalcPnlError"
        return out
    x2_power = calc_pnl_x * calc_pnl_y * x1 // y1  # math.rs calc_x_power, U256
    x2 = isqrt(x2_power)  # U256::integer_sqrt, floor
    y2 = x2 * y1 // x1
    out.update({"x2_power": x2_power, "x2": x2, "y2": y2})
    if x2 > x1 or y2 > y1:
        out["error"] = "checked_sub panic"
        return out
    diff_x, diff_y = x1 - x2, y1 - y2
    delta_x, delta_y = diff_x * num // den, diff_y * num // den
    pc_pnl = amm_restore(diff_x, pc_dec, sysv) * num // den
    coin_pnl = amm_restore(diff_y, coin_dec, sysv) * num // den
    booked = pc_pnl != 0 and coin_pnl != 0
    if not booked:
        delta_x = delta_y = 0
    out.update(
        {
            "diff_x": diff_x,
            "diff_y": diff_y,
            "restored_diff_pc": amm_restore(diff_x, pc_dec, sysv),
            "restored_diff_coin": amm_restore(diff_y, coin_dec, sysv),
            "pc_pnl_amount": pc_pnl if booked else 0,
            "coin_pnl_amount": coin_pnl if booked else 0,
            "booked": booked,
            "delta_x": delta_x,
            "delta_y": delta_y,
            "pool_pc_after": pool_pc - (pc_pnl if booked else 0),
            "pool_coin_after": pool_coin - (coin_pnl if booked else 0),
            # WithdrawPnl L1531-1532: baseline = x1 - delta
            "baseline_after_x": x1 - delta_x,
            "baseline_after_y": y1 - delta_y,
        }
    )
    return out


def amm_swap_base_in(amount_in, in_reserve, out_reserve, num=25, den=10_000):
    fee = ceil_div(amount_in * num, den)  # processor.rs L1970-1975
    after = amount_in - fee
    out = after * out_reserve // (in_reserve + after)  # math.rs swap_token_amount_base_in
    return fee, after, out


def amm_swap_base_out_program(amount_out, in_reserve, out_reserve, num=25, den=10_000):
    before_fee = ceil_div(in_reserve * amount_out, out_reserve - amount_out)  # math.rs L327-366
    amount_in = ceil_div(before_fee * den, den - num)  # processor.rs L2172-2191
    return before_fee, amount_in


def amm_compute_amount_in_sdk(amount_out, in_reserve, out_reserve, num=25, den=10_000):
    # SDK liquidity.ts L1190-1210 (unchanged 32a184e..44d856a): both divisions floor, fee fixed at 25/10_000
    without_fee = in_reserve * amount_out // (out_reserve - amount_out)
    return without_fee, without_fee * den // (den - num)


def idealised_settled_k(k0: Fraction, k1: Fraction, alpha: Fraction) -> tuple[Decimal, Decimal, Decimal]:
    """Continuous model: K_s = K0 * (alpha + (1-alpha) * sqrt(K1/K0))^2."""
    K0, K1, a = Decimal(k0.numerator) / Decimal(k0.denominator), Decimal(k1.numerator) / Decimal(k1.denominator), Decimal(alpha.numerator) / Decimal(alpha.denominator)
    r = (K1 / K0).sqrt()
    ks = K0 * (a + (1 - a) * r) ** 2
    k_lin = K0 + (1 - a) * (K1 - K0)
    gap = a * (1 - a) * K0 * (r - 1) ** 2  # k_lin - ks, derived identity
    return ks, k_lin, gap


def check_amm_v4() -> dict:
    summary: dict = {}
    # --- MATH-AMMV4-004: the worked example on products/amm-v4/math ---
    coin0, pc0 = 1_000_000_000_000, 2_000_000_000_000
    fee, after, out = amm_swap_base_in(1_000_000_000, coin0, pc0)
    record("MATH-AMMV4-004", "swap fee", {"amount_in": 1_000_000_000}, 2_500_000, fee, "ceil(amount_in*25/10_000)")
    record("MATH-AMMV4-004", "amount_out", {"coin": coin0, "pc": pc0}, 1_993_011_970, out, "floor")
    coin1, pc1 = coin0 + 1_000_000_000, pc0 - out
    record("MATH-AMMV4-004", "pc reserve after swap", {}, 1_998_006_988_030, pc1, "exact")
    k0, k1 = coin0 * pc0, coin1 * pc1
    record("MATH-AMMV4-004", "k after swap (first 10 significant digits)", {}, "2.000004995E24", f"{Decimal(k1):.9E}".replace("+", ""), "display")
    s = amm_calc_take_pnl(calc_pnl_x=pc0, calc_pnl_y=coin0, pool_pc=pc1, pool_coin=coin1, pc_dec=6, coin_dec=6)
    record("MATH-AMMV4-004", "x2", {}, 1_998_004_493_014, s["x2"], "isqrt floor")
    record("MATH-AMMV4-004", "y2", {}, 1_000_998_749_998, s["y2"], "floor")
    record("MATH-AMMV4-004", "pnl_pc", {}, 299_401, s["pc_pnl_amount"], "floor(diff*12/100)")
    record("MATH-AMMV4-004", "pnl_coin", {}, 150_000, s["coin_pnl_amount"], "floor(diff*12/100)")
    k_after = s["pool_pc_after"] * s["pool_coin_after"]
    record("MATH-AMMV4-004", "k after realisation (first 10 significant digits)", {}, "2.000004396E24", f"{Decimal(k_after):.9E}".replace("+", ""), "display")
    ks, k_lin, gap = idealised_settled_k(Fraction(k0), Fraction(k1), Fraction(12, 100))
    summary["worked_example"] = {
        "k0": k0,
        "k1": k1,
        "k_after_integer": k_after,
        "k_after_idealised_sqrt_model": str(ks.quantize(Decimal(1))),
        "k_after_if_exactly_12pct_of_k_growth_removed": str(k_lin.quantize(Decimal(1))),
        "gap_k_lin_minus_k_s": str(gap.quantize(Decimal(1))),
        "removed_fraction_of_k_growth_integer": str((Decimal(k1 - k_after) / Decimal(k1 - k0)).quantize(Decimal("1e-12"))),
        "settlement": s,
        "protocol_value_in_pc_units_at_post_swap_price": str((Decimal(s["pc_pnl_amount"]) + Decimal(s["coin_pnl_amount"]) * Decimal(pc1) / Decimal(coin1)).quantize(Decimal("1"))),
        "twelve_pct_of_fee_in_pc_units_at_post_swap_price": str((Decimal(300_000) * Decimal(pc1) / Decimal(coin1)).quantize(Decimal("1"))),
    }

    # --- MATH-AMMV4-001: removed fraction of k-growth grows with growth ---
    rows = []
    for growth_pct in [Fraction(1, 10000), Fraction(1, 100), Fraction(10, 100), Fraction(100, 100), Fraction(300, 100)]:
        g = 1 + growth_pct
        r = (Decimal(g.numerator) / Decimal(g.denominator)).sqrt()
        a = Decimal("0.12")
        removed = a + a * (1 - a) * (r - 1) / (r + 1)
        rows.append({"k_growth": f"{float(growth_pct) * 100:g}%", "sqrt_k_ratio_r": str(r.quantize(Decimal("1e-9"))), "fraction_of_k_growth_removed": str(removed.quantize(Decimal("1e-6"))), "fraction_of_sqrt_k_growth_removed": "0.12"})
    summary["idealised_removed_fraction_table"] = rows
    record("MATH-AMMV4-001", "k quadrupled: removed share of k-growth is not 12%", {"K1/K0": 4}, "0.155200", rows[4]["fraction_of_k_growth_removed"], "real-number model", "alpha + alpha(1-alpha)(r-1)/(r+1) with r=2")

    # --- integer settlement with asymmetric decimals, both orientations ---
    asym = []
    for label, pc_dec, coin_dec in [("pc 6 dec, coin 9 dec", 6, 9), ("pc 9 dec, coin 6 dec", 9, 6)]:
        sysv = amm_sys_decimal_value(pc_dec, coin_dec)
        pool_pc0, pool_coin0 = 150_000 * 10**pc_dec, 1_000 * 10**coin_dec
        bx, by = amm_normalize(pool_pc0, pc_dec, sysv), amm_normalize(pool_coin0, coin_dec, sysv)
        # 400 swaps alternating direction, each 0.5% of the input reserve, default 0.25% fee
        pc, coin = pool_pc0, pool_coin0
        for i in range(400):
            if i % 2 == 0:
                amt = coin // 200
                _, _, o = amm_swap_base_in(amt, coin, pc)
                coin, pc = coin + amt, pc - o
            else:
                amt = pc // 200
                _, _, o = amm_swap_base_in(amt, pc, coin)
                pc, coin = pc + amt, coin - o
        st = amm_calc_take_pnl(bx, by, pc, coin, pc_dec, coin_dec)
        k_before = Fraction(pc * coin)
        k_after = Fraction(st["pool_pc_after"] * st["pool_coin_after"])
        k_base = Fraction(amm_restore(bx, pc_dec, sysv) * amm_restore(by, coin_dec, sysv))
        removed_k = (k_before - k_after) / (k_before - k_base)
        ks, k_lin, _ = idealised_settled_k(k_base, k_before, Fraction(12, 100))
        asym.append({"case": label, "settlement": st, "fraction_of_k_growth_removed_integer": f"{float(removed_k):.9f}", "k_after_integer": int(k_after), "k_after_idealised": str(ks.quantize(Decimal(1))), "k_after_if_exactly_12pct": str(k_lin.quantize(Decimal(1)))})
        record("MATH-AMMV4-001", f"asymmetric decimals settle without error ({label})", {"pc_dec": pc_dec, "coin_dec": coin_dec}, True, st.get("booked") is True and "error" not in st, "port")
    summary["asymmetric_decimals"] = asym

    # --- dust: one side rounds to zero -> nothing booked, baseline resets to current reserves ---
    pc_d, coin_d = 2_000_000_000_000, 1_000_000_000_000
    fee, after, o = amm_swap_base_in(3, coin_d, pc_d)  # 3 coin units in
    st = amm_calc_take_pnl(pc_d, coin_d, pc_d - o, coin_d + 3, 6, 6)
    record("MATH-AMMV4-001", "dust growth books nothing", {"amount_in": 3}, False, st["booked"], "both pnl amounts must be non-zero")
    record("MATH-AMMV4-001", "baseline resets to current reserves when nothing is booked", {}, [st["x1"], st["y1"]], [st["baseline_after_x"], st["baseline_after_y"]], "WithdrawPnl L1531-1532 with delta=0")
    summary["dust_case"] = {"swap_out": o, "settlement": st}

    # --- k below baseline -> CalcPnlError ---
    st = amm_calc_take_pnl(2_000_000, 1_000_000, 1_999_999, 1_000_000, 6, 6)
    record("MATH-AMMV4-001", "k below baseline", {}, "CalcPnlError", st.get("error"), "guard L189-191")

    # --- randomized: consistent history never panics; booked amounts track the idealised model ---
    rng = random.Random(20261127)
    worst_rel = Fraction(0)
    panics = 0
    for _ in range(2000):
        pc_dec, coin_dec = rng.choice([(6, 6), (6, 9), (9, 6), (5, 8), (8, 2)])
        sysv = amm_sys_decimal_value(pc_dec, coin_dec)
        pc = rng.randint(10**(pc_dec + 2), 10**(pc_dec + 9))
        coin = rng.randint(10**(coin_dec + 2), 10**(coin_dec + 9))
        bx, by = amm_normalize(pc, pc_dec, sysv), amm_normalize(coin, coin_dec, sysv)
        for _ in range(rng.randint(1, 30)):
            if rng.random() < 0.5:
                amt = max(1, coin * rng.randint(1, 500) // 10_000)
                _, _, o = amm_swap_base_in(amt, coin, pc)
                if o == 0 or o >= pc:
                    continue
                coin, pc = coin + amt, pc - o
            else:
                amt = max(1, pc * rng.randint(1, 500) // 10_000)
                _, _, o = amm_swap_base_in(amt, pc, coin)
                if o == 0 or o >= coin:
                    continue
                pc, coin = pc + amt, coin - o
        st = amm_calc_take_pnl(bx, by, pc, coin, pc_dec, coin_dec)
        if "error" in st:
            panics += 1
            continue
        if st["booked"]:
            # idealised booked pc = alpha * (x1 - x1/r), in native pc units
            r = (Decimal(st["x1"] * st["y1"]) / Decimal(bx * by)).sqrt()
            ideal_pc = Decimal("0.12") * (Decimal(st["x1"]) - Decimal(st["x1"]) / r) * Decimal(10**pc_dec) / Decimal(sysv)
            if ideal_pc > 100:
                rel = abs(Fraction(str(ideal_pc)) - st["pc_pnl_amount"]) / Fraction(str(ideal_pc))
                worst_rel = max(worst_rel, rel)
    record("MATH-AMMV4-001", "2000 seeded random histories: no checked_sub panic", {"seed": 20261127}, 0, panics, "port")
    summary["random_histories"] = {"cases": 2000, "seed": 20261127, "panics": panics, "worst_relative_gap_booked_pc_vs_idealised_when_ideal_gt_100_units": f"{float(worst_rel):.3e}"}

    # --- MATH-AMMV4-011: SDK computeAmountIn floors both divisions; program ceils both ---
    vecs = []
    for amount_out, rin, rout in [(1_993_011_970, 1_000_000_000_000, 2_000_000_000_000), (1, 1_000_000_007, 999_999_991), (12_345, 5_000_000, 7_000_000)]:
        pb, pin = amm_swap_base_out_program(amount_out, rin, rout)
        sb, sin = amm_compute_amount_in_sdk(amount_out, rin, rout)
        vecs.append({"amount_out": amount_out, "in_reserve": rin, "out_reserve": rout, "program_amount_in": pin, "sdk_amount_in": sin, "program_before_fee": pb, "sdk_before_fee": sb})
    record("MATH-AMMV4-011", "SDK computeAmountIn vs program, 1 unit out", {"amount_out": 1, "in_reserve": 1_000_000_007, "out_reserve": 999_999_991}, {"program": 3, "sdk": 1}, {"program": vecs[1]["program_amount_in"], "sdk": vecs[1]["sdk_amount_in"]}, "SDK floor/floor vs program ceil/ceil")
    record("MATH-AMMV4-011", "SDK computeAmountIn vs program, worked-example size", {"amount_out": 1_993_011_970}, {"program": 1_000_000_000, "sdk": 999_999_998}, {"program": vecs[0]["program_amount_in"], "sdk": vecs[0]["sdk_amount_in"]}, "SDK floor/floor vs program ceil/ceil")
    summary["sdk_compute_amount_in"] = vecs

    # --- MATH-AMMV4-007: deposit and withdraw rounding ---
    coin_r, pc_r, lp = 1_000_000_007, 2_000_000_011, 1_414_213_562
    deduct_pc = ceil_div(10_000_000 * pc_r, coin_r)
    mint_lp = 10_000_000 * lp // coin_r
    record("MATH-AMMV4-007", "deposit paired side rounds up", {"max_coin": 10_000_000, "coin": coin_r, "pc": pc_r}, 20_000_000, deduct_pc, "ceil (floor would give 19,999,999)")
    record("MATH-AMMV4-007", "deposit minted LP rounds down", {"lp_amount": lp}, 14_142_135, mint_lp, "floor")
    record("MATH-AMMV4-007", "withdraw coin rounds down", {"burn": 1_000_000}, 707_106, 1_000_000 * coin_r // lp, "floor")
    return summary


# ---------------------------------------------------------------------------
# CPMM (raydium-cp-swap 3d69122)
# ---------------------------------------------------------------------------
D = 1_000_000


def cp_trading_fee(a, r):
    return ceil_div(a * r, D)


def cp_floor(a, r, d=D):
    return a * r // d


def cp_pre_fee(post, r):
    return post if r == 0 else ceil_div(post * D, D - r)


def cp_swap_base_input(inp, x, y, tr, cr, pr, fr, creator_on_input):
    """curve/calculator.rs swap_base_input."""
    creator = 0
    if creator_on_input:
        total = cp_trading_fee(inp, tr + cr)
        creator = cp_floor(total, cr, tr + cr)  # split_creator_fee
        trade = total - creator
        net = inp - total
    else:
        trade = cp_trading_fee(inp, tr)
        net = inp - trade
    protocol, fund = cp_floor(trade, pr), cp_floor(trade, fr)
    swapped = net * y // (x + net)
    if creator_on_input:
        out = swapped
    else:
        creator = cp_trading_fee(swapped, cr)  # Fees::creator_fee is ceil
        out = swapped - creator
    return {"trade_fee": trade, "creator_fee": creator, "protocol_fee": protocol, "fund_fee": fund, "net_in": net, "swapped": swapped, "out": out, "new_x": x + net, "new_y": y - swapped}


def cp_swap_base_output(out, x, y, tr, cr, pr, fr, creator_on_input):
    creator = 0
    if creator_on_input:
        actual_out = out
    else:
        actual_out = cp_pre_fee(out, cr)
        creator = actual_out - out
    swapped_in = ceil_div(x * actual_out, y - actual_out)
    if creator_on_input:
        inp = cp_pre_fee(swapped_in, tr + cr)
        total = inp - swapped_in
        creator = cp_floor(total, cr, tr + cr)
        trade = total - creator
    else:
        inp = cp_pre_fee(swapped_in, tr)
        trade = inp - swapped_in
    return {"amount_in": inp, "trade_fee": trade, "creator_fee": creator, "protocol_fee": cp_floor(trade, pr), "fund_fee": cp_floor(trade, fr), "gross_out": actual_out}


def cp_sdk_0285_swap_base_input(inp, x, y, tr, cr, pr, fr, creator_on_input):
    """SDK 32a184e curve/calculator.ts L44-93: trade and creator fees rounded up separately."""
    trade = cp_trading_fee(inp, tr)
    creator = 0
    if creator_on_input:
        creator = cp_trading_fee(inp, cr)
        net = inp - trade - creator
    else:
        net = inp - trade
    swapped = net * y // (x + net)
    out = swapped if creator_on_input else swapped - cp_trading_fee(swapped, cr)
    return {"trade_fee": trade, "creator_fee": creator if creator_on_input else cp_trading_fee(swapped, cr), "net_in": net, "out": out}


def check_cpmm() -> dict:
    summary: dict = {}
    x, y = 1_000_000_000_000, 2_000_000_000_000
    r = cp_swap_base_input(1_000_000_000, x, y, 2500, 0, 120_000, 40_000, False)
    record("MATH-CPMM-004", "trade fee", {}, 2_500_000, r["trade_fee"], "ceil")
    record("MATH-CPMM-004", "protocol fee", {}, 300_000, r["protocol_fee"], "floor")
    record("MATH-CPMM-004", "fund fee", {}, 100_000, r["fund_fee"], "floor")
    record("MATH-CPMM-004", "amount_out", {}, 1_993_011_970, r["out"], "floor(net*y/(x+net))")
    wrong = y - (x * y) // (x + r["net_in"])
    record("MATH-CPMM-004", "superseded form y - floor(x*y/(x+net)) rounds the output up", {}, 1_993_011_971, wrong, "old docs formula")
    check = (x + r["net_in"]) * (y - r["swapped"])
    record("MATH-CPMM-005", "swap check (x+net)(y-out) >= x*y", {}, True, check >= x * y, "require_gte constant_after >= constant_before")
    record("MATH-CPMM-004", "swap check product, first 15 significant digits", {}, "2.00000000000056E24", f"{Decimal(check):.14E}".replace("+", ""), "display")
    curve_x = x + 1_000_000_000 - 400_000
    record("MATH-CPMM-004", "k_next, first 10 significant digits", {}, "2.000004196E24", f"{Decimal(curve_x * (y - r['out'])):.9E}".replace("+", ""), "display")

    r2 = cp_swap_base_input(1_000_000_000, x, y, 2500, 1000, 120_000, 40_000, True)
    record("MATH-CPMM-006", "combined input fee, creator 0.10%", {}, [3_500_000 - 2_500_000, 2_500_000, 996_500_000], [r2["creator_fee"], r2["trade_fee"], r2["net_in"]], "ceil once, split floor")

    # MATH-CPMM-007: 1,000 units on tier 0 (0.25% trade, 0.05% creator), creator fee on input
    prog = cp_swap_base_input(1000, 10**12, 10**12, 2500, 500, 120_000, 40_000, True)
    sdk85 = cp_sdk_0285_swap_base_input(1000, 10**12, 10**12, 2500, 500, 120_000, 40_000, True)
    record("MATH-CPMM-007", "program total input fee", {"amount_in": 1000}, 3, prog["trade_fee"] + prog["creator_fee"], "ceil(1000*3000/1e6)")
    record("MATH-CPMM-007", "SDK 0.2.85-alpha total input fee", {"amount_in": 1000}, 4, sdk85["trade_fee"] + sdk85["creator_fee"], "ceil(2.5)+ceil(0.5)")
    record("MATH-CPMM-007", "equal reserves: SDK 0.2.85 quotes 1 unit less", {"reserves": "10^12 / 10^12"}, 1, prog["out"] - sdk85["out"], "floor")
    prog_b = cp_swap_base_input(1000, 10**9, 10**15, 2500, 500, 120_000, 40_000, True)
    sdk_b = cp_sdk_0285_swap_base_input(1000, 10**9, 10**15, 2500, 500, 120_000, 40_000, True)
    record("MATH-CPMM-007", "10^9 in / 10^15 out: SDK 0.2.85 shortfall", {"reserves": "10^9 / 10^15"}, 999_998, prog_b["out"] - sdk_b["out"], "floor")
    # SDK 0.2.87 (44d856a) swapBaseInput uses the same operations as the program port (source-inspected, not run).
    rng = random.Random(20261127)
    over = 0
    for _ in range(4000):
        tr = rng.choice([2500, 3000, 5000, 10_000, 20_000, 40_000])
        cr = rng.choice([500, 1000, 5000, 21_053])
        xx, yy = rng.randint(10**6, 10**15), rng.randint(10**6, 10**15)
        amt = rng.randint(1, xx // 10)
        p = cp_swap_base_input(amt, xx, yy, tr, cr, 120_000, 40_000, True)
        s85 = cp_sdk_0285_swap_base_input(amt, xx, yy, tr, cr, 120_000, 40_000, True)
        fee_gap = (s85["trade_fee"] + s85["creator_fee"]) - (p["trade_fee"] + p["creator_fee"])
        assert fee_gap in (0, 1), fee_gap
        over += fee_gap
    record("MATH-CPMM-007", "SDK 0.2.85 total input fee is the program's or one unit more (4,000 seeded cases)", {"seed": 20261127}, True, over > 0, "ceil(a)+ceil(b) - ceil(a+b) in {0,1}")
    summary["sdk_0285_one_unit_higher_cases_of_4000"] = over
    summary["sdk_0287_note"] = "SDK 0.2.87-alpha source (44d856a) computes totalFee = tradingFee(in, trade+creator), creatorFee = splitCreatorFee(totalFee, ...), the same operations as the program port; no separate port is kept here because the operations are identical."

    # output-side creator fee rounds up
    r3 = cp_swap_base_input(1_000_000_000, x, y, 2500, 500, 120_000, 40_000, False)
    record("MATH-CPMM-006", "output-side creator fee", {"gross_out": 1_993_011_970, "creator_fee_rate": 500}, 996_506, r3["creator_fee"], "ceil(gross_out*rate/1e6)")

    # exact output, both creator-fee sides
    o1 = cp_swap_base_output(1_993_011_970, x, y, 2500, 0, 120_000, 40_000, True)
    record("MATH-CPMM-009", "exact-output inverts exact-input (creator off)", {"amount_out": 1_993_011_970}, True, o1["amount_in"] <= 1_000_000_000, "ceil, ceil")
    o2 = cp_swap_base_output(1_000_000, x, y, 2500, 500, 120_000, 40_000, False)
    record("MATH-CPMM-009", "exact-output, creator fee on output: gross-up before the curve", {"amount_out": 1_000_000}, 1_000_501, o2["gross_out"], "ceil(out*1e6/(1e6-rate))")

    # MATH-CPMM-001: dollar example in base units (USDC 6 decimals, $1,000)
    r4 = cp_swap_base_input(1_000_000_000, x, y, 2500, 500, 120_000, 40_000, True)
    shared = cp_floor(r4["creator_fee"], 50_000)
    record("MATH-CPMM-001", "$1,000 at tier 0 with creator fee on input", {}, [2_500_000, 500_000, 25_000, 475_000], [r4["trade_fee"], r4["creator_fee"], shared, r4["creator_fee"] - shared], "ceil total, floor split, floor share")

    # MATH-CPMM-002: protocol share of creator fee floors (dust to creator)
    record("MATH-CPMM-002", "share of 19 units at 5%", {"creator_fee": 19, "share_rate": 50_000}, 0, cp_floor(19, 50_000), "floor")
    record("MATH-CPMM-002", "share of 20 units at 5%", {"creator_fee": 20, "share_rate": 50_000}, 1, cp_floor(20, 50_000), "floor")

    # MATH-CPMM-010: LP initialisation and the 100-unit lock
    for v0, v1, e in [(10**9, 2 * 10**9, 1_414_213_462), (10_000, 1, 0), (99, 101, "InitLpAmountTooLess")]:
        liq = isqrt(v0 * v1)
        record("MATH-CPMM-010", f"initial LP minted for vaults {v0}/{v1}", {"vault_0": v0, "vault_1": v1}, e, liq - 100 if liq >= 100 else "InitLpAmountTooLess", "floor(sqrt(v0*v1)) - 100")

    # MATH-CPMM-011: deposit ceiling keeps a zero side at zero (constant_product.rs L52-66)
    lp_amt, supply, v0, v1 = 1, 10**9, 10**9 * 3, 10**8
    t0 = lp_amt * v0 // supply
    t1 = lp_amt * v1 // supply
    t0c = t0 + (1 if (lp_amt * v0) % supply and t0 > 0 else 0)
    t1c = t1 + (1 if (lp_amt * v1) % supply and t1 > 0 else 0)
    record("MATH-CPMM-011", "deposit ceiling does not lift a zero side", {"lp": 1, "supply": supply, "v0": v0, "v1": v1}, [3, 0], [t0c, t1c], "ceil only when floor > 0")

    summary["sdk_0285_vs_program_tier0_1000_units"] = {"program": prog, "sdk_0285": sdk85}
    return summary


# ---------------------------------------------------------------------------
# CLMM (raydium-clmm 6d7a0f82)
# ---------------------------------------------------------------------------
TICK_CONSTS = [
    (0x2, 0xfff97272373d4000), (0x4, 0xfff2e50f5f657000), (0x8, 0xffe5caca7e10f000), (0x10, 0xffcb9843d60f7000),
    (0x20, 0xff973b41fa98e800), (0x40, 0xff2ea16466c9b000), (0x80, 0xfe5dee046a9a3800), (0x100, 0xfcbe86c7900bb000),
    (0x200, 0xf987a7253ac65800), (0x400, 0xf3392b0822bb6000), (0x800, 0xe7159475a2caf000), (0x1000, 0xd097f3bdfd2f2000),
    (0x2000, 0xa9f746462d9f8000), (0x4000, 0x70d869a156f31c00), (0x8000, 0x31be135f97ed3200), (0x10000, 0x9aa508b5b85a500),
    (0x20000, 0x5d6af8dedc582c), (0x40000, 0x2216e584f5fa),
]
FEE_D = 1_000_000


def clmm_sqrt_price_at_tick(tick: int) -> int:
    a = abs(tick)
    ratio = 0xfffcb933bd6fb800 if a & 1 else Q64
    for bit, c in TICK_CONSTS:
        if a & bit:
            ratio = (ratio * c) >> 64
    if tick > 0:
        ratio = U128_MAX // ratio
    return ratio


def clmm_next_sqrt_from_amount0_up(sp, liq, amount, add):
    if amount == 0:
        return sp
    n1 = liq << 64
    if add:
        product = amount * sp
        denom = n1 + product
        return ceil_div(n1 * sp, denom)
    return ceil_div(n1 * sp, n1 - amount * sp)


def clmm_next_sqrt_from_amount1_down(sp, liq, amount, add):
    if amount == 0:
        return sp
    if add:
        return sp + (amount << 64) // liq
    return sp - ceil_div(amount << 64, liq)


def clmm_delta_amounts_for_swap(a, b, liq, zero_for_one):
    if a > b:
        a, b = b, a
    amount_1_x64 = liq * (b - a)
    prod = a * b
    if zero_for_one:
        ain, aout = ceil_div(amount_1_x64 << 64, prod), amount_1_x64 >> 64
    else:
        ain, aout = (amount_1_x64 + U64_MAX) >> 64, (amount_1_x64 << 64) // prod
    if ain > U64_MAX or aout > U64_MAX:
        raise OverflowError("MaxTokenOverflow")
    return ain, aout


def clmm_compute_swap(sp, target, liq, remaining, fee_rate, base_input, zero_for_one, fee_on_input):
    """libraries/swap_math.rs compute_swap."""
    if base_input:
        calc = remaining * (FEE_D - fee_rate) // FEE_D if fee_on_input else remaining
    else:
        calc = remaining if fee_on_input else ceil_div(remaining * FEE_D, FEE_D - fee_rate)
    reach = None
    try:
        ain_t, aout_t = clmm_delta_amounts_for_swap(target, sp, liq, zero_for_one)
        limit = ain_t if base_input else aout_t
        if calc >= limit:
            reach = (ain_t, aout_t)
    except OverflowError:
        reach = None
    if reach:
        nxt, ain, aout = target, reach[0], reach[1]
    else:
        if base_input:
            nxt = clmm_next_sqrt_from_amount0_up(sp, liq, calc, True) if zero_for_one else clmm_next_sqrt_from_amount1_down(sp, liq, calc, True)
        else:
            nxt = clmm_next_sqrt_from_amount1_down(sp, liq, calc, False) if zero_for_one else clmm_next_sqrt_from_amount0_up(sp, liq, calc, False)
        ain, aout = clmm_delta_amounts_for_swap(nxt, sp, liq, zero_for_one)
    full = nxt == target
    if base_input:
        if fee_on_input:
            fee = remaining - ain if not full else ceil_div(ain * fee_rate, FEE_D - fee_rate)
        else:
            fee = ceil_div(aout * fee_rate, FEE_D)
            aout -= fee
            if not full:
                ain = remaining
    else:
        if fee_on_input:
            aout = min(aout, remaining)
            fee = ceil_div(ain * fee_rate, FEE_D - fee_rate)
        else:
            fee = ceil_div(aout * fee_rate, FEE_D)
            net = aout - fee
            if net > remaining:
                fee, aout = aout - remaining, remaining
            else:
                aout = net
    return {"sqrt_next": nxt, "reached_target": full, "amount_in": ain, "amount_out": aout, "fee": fee}


def clmm_split_fees(fee, protocol_rate, fund_rate, liquidity):
    p = fee * protocol_rate // FEE_D if protocol_rate else 0
    f = fee * fund_rate // FEE_D if fund_rate else 0
    lp = fee - p - f
    if liquidity > 0:
        return {"protocol": p, "fund": f, "lp": lp, "fee_growth_delta_x64": lp * Q64 // liquidity}
    return {"protocol": p + lp, "fund": f, "lp": 0, "fee_growth_delta_x64": 0}


def clmm_dynamic_fee_rate(vol_acc, tick_spacing, dfc):
    crossed = vol_acc * tick_spacing
    assert crossed <= 0xFFFFFFFF
    rate = ceil_div(dfc * crossed * crossed, 100_000 * 10_000 * 10_000)
    return min(rate, 100_000)


def clmm_update_reference(state, tick_spacing_index, now):
    dt = max(0, now - state["last_update_timestamp"])
    s = dict(state)
    if dt < s["filter_period"]:
        s["branch"] = "no update"
    elif dt < s["decay_period"]:
        s["tick_spacing_index_reference"] = tick_spacing_index
        s["volatility_reference"] = s["volatility_accumulator"] * s["reduction_factor"] // 10_000
        s["last_update_timestamp"] = now
        s["branch"] = "decay"
    else:
        s["tick_spacing_index_reference"] = tick_spacing_index
        s["volatility_reference"] = 0
        s["last_update_timestamp"] = now
        s["branch"] = "reset"
    return s


def clmm_tick_spacing_index(tick, spacing):
    # pool_fee.rs tick_spacing_index_from_tick (Rust `/` truncates toward zero)
    q = int(tick / spacing)
    if tick % spacing == 0 or tick >= 0:
        return q
    return q - 1


def clmm_settle_partial(settle_base, tick_ratio, order_ratio):
    num = settle_base * tick_ratio
    ideal_remaining = num // order_ratio
    exact = num % order_ratio == 0
    total_filled = max(0, settle_base - ideal_remaining)
    if total_filled == 0:
        return {"ideal_remaining": ideal_remaining, "effective_filled": 0, "exact": exact}
    return {"ideal_remaining": ideal_remaining, "effective_filled": total_filled if exact else total_filled - 1, "exact": exact}


def check_clmm() -> dict:
    summary: dict = {}
    sp0 = clmm_sqrt_price_at_tick(0)
    sp_m60 = clmm_sqrt_price_at_tick(-60)
    record("MATH-CLMM-002", "sqrt price at tick 0", {}, Q64, sp0, "tick_math")
    summary["sqrt_price_tick_minus_60_x64"] = sp_m60
    summary["sqrt_price_tick_minus_60"] = str((Decimal(sp_m60) / Decimal(Q64)).quantize(Decimal("1e-9")))
    # worked example on products/clmm/math: L = 1,000,000 (unscaled u128), 1,000 token0 in, fee 500, FromInput pool
    step = clmm_compute_swap(sp0, sp_m60, 1_000_000, 1000, 500, True, True, True)
    record("MATH-CLMM-002", "worked example: partial step fee = remaining - amount_in", {"L": 1_000_000, "amount": 1000, "fee_rate": 500}, 1, step["fee"], "remaining - amount_in")
    record("MATH-CLMM-002", "worked example: amount_out", {}, 998, step["amount_out"], "floor")
    ain_t, _ = clmm_delta_amounts_for_swap(sp_m60, sp0, 1_000_000, True)
    record("MATH-CLMM-002", "worked example: token0 needed to reach tick -60", {}, 3005, ain_t, "ceil", "the page shows about 3004.4 as a real number; the program rounds the input up")
    summary["worked_example_step"] = step
    summary["worked_example_amount0_to_tick_minus_60_ceil"] = ain_t
    # The page also states L = 1_000_000 x 2^64. With that liquidity the example's numbers do not reproduce:
    step_scaled = clmm_compute_swap(sp0, sp_m60, 1_000_000 * Q64, 1000, 500, True, True, True)
    summary["worked_example_if_L_is_1e6_times_2_64"] = step_scaled
    record("MATH-CLMM-002", "with L = 1e6 * 2^64 the step cannot move the price: whole input becomes fee", {}, {"amount_in": 0, "amount_out": 0, "fee": 1000}, {k: step_scaled[k] for k in ("amount_in", "amount_out", "fee")}, "fee = remaining - amount_in", "the page states this L but computes with L = 1,000,000")

    # fee branches
    sp_m6000 = clmm_sqrt_price_at_tick(-6000)
    full = clmm_compute_swap(sp0, sp_m6000, 10**9, 10**12, 2500, True, True, True)
    record("MATH-CLMM-002", "full step, fee on input", {"amount_in": 349_838_562}, 876_789, full["fee"], "ceil(amount_in*f/(1e6-f))")
    out_side = clmm_compute_swap(sp0, sp_m60, 10**12, 10**6, 2500, True, True, False)
    record("MATH-CLMM-002", "exact-input, fee on output, partial step charges the full input", {}, 10**6, out_side["amount_in"], "amount_in = amount_remaining")
    eo_in = clmm_compute_swap(sp0, sp_m60, 10**12, 10**6, 2500, False, True, True)
    record("MATH-CLMM-002", "exact-output, fee on input", {"amount_in": 1_000_002}, 2_507, eo_in["fee"], "ceil(amount_in*f/(1e6-f))")
    eo_out = clmm_compute_swap(sp0, sp_m60, 10**12, 10**6, 2500, False, True, False)
    record("MATH-CLMM-002", "exact-output, fee on output: net output equals request", {}, 10**6, eo_out["amount_out"], "gross = ceil(out*1e6/(1e6-f)); fee = ceil(gross*f/1e6), capped")
    summary["fee_branches"] = {"full_step_fee_on_input": full, "exact_in_fee_on_output_partial": out_side, "exact_out_fee_on_input": eo_in, "exact_out_fee_on_output": eo_out}

    # split, including zero active liquidity
    record("MATH-CLMM-003", "fee split, tier 0.25% fee 1,001 units", {}, {"protocol": 120, "fund": 40}, {k: clmm_split_fees(1001, 120_000, 40_000, 10**9)[k] for k in ("protocol", "fund")}, "floor")
    record("MATH-CLMM-003", "no active liquidity: LP portion goes to protocol", {}, 1001 - 40, clmm_split_fees(1001, 120_000, 40_000, 0)["protocol"], "spilt_fees else-branch")

    # dynamic fee: live on-chain config index 3 (2026-11-22 evidence): filter 30, decay 900, rf 5000, dfc 1736, max 200000
    for va, ts, e in [(0, 60, 0), (10_000, 60, 63), (200_000, 60, 24_999), (35_000, 1, 1)]:
        record("MATH-CLMM-007", f"dynamic surcharge va={va} ts={ts}", {"dfc": 1736}, e, clmm_dynamic_fee_rate(va, ts, 1736), "ceil(dfc*(va*ts)^2/10^13), clamp 100_000")
    record("MATH-CLMM-007", "dynamic surcharge clamps at 10%", {"va": 500_000, "ts": 60, "dfc": 99_999}, 100_000, clmm_dynamic_fee_rate(500_000, 60, 99_999), "min(.., 100_000)")
    record("MATH-CLMM-007", "dynamic surcharge rounds a tiny value up to 1", {"va": 1, "ts": 1}, 1, clmm_dynamic_fee_rate(1, 1, 1736), "ceil")
    base = {"filter_period": 30, "decay_period": 900, "reduction_factor": 5000, "volatility_accumulator": 123_457, "volatility_reference": 40_000, "tick_spacing_index_reference": -3, "last_update_timestamp": 1_000}
    expect = {29: "no update", 30: "decay", 31: "decay", 899: "decay", 900: "reset", 901: "reset"}
    for dt, br in expect.items():
        record("MATH-CLMM-007", f"update_reference at dt={dt}", {"filter": 30, "decay": 900}, br, clmm_update_reference(base, -5, 1_000 + dt)["branch"], "< filter: none; < decay: decay; else reset")
    record("MATH-CLMM-007", "decay floors vol_ref", {"vol_acc": 123_457, "rf": 5000}, 61_728, clmm_update_reference(base, -5, 1_030)["volatility_reference"], "floor(vol_acc*rf/10_000)")
    for t, s_, e in [(-1, 60, -1), (-60, 60, -1), (-61, 60, -2), (59, 60, 0), (-120, 60, -2), (-121, 60, -3)]:
        record("MATH-CLMM-007", f"tick_spacing_index({t}, {s_})", {}, e, clmm_tick_spacing_index(t, s_), "floor division")

    # bitmap coverage: 512 arrays of 60 ticks each side of zero
    record("MATH-CLMM-010", "default bitmap reaches MAX_TICK at spacing 15", {"MAX_TICK": 443_636}, True, 512 * 60 * 15 >= 443_636, "512*60*s")
    record("MATH-CLMM-010", "default bitmap falls short at spacing 14", {}, False, 512 * 60 * 14 >= 443_636, "512*60*s")

    # limit-order settlement (partial phase): settle_base 1,000, tick ratio 1/3 of order ratio, inexact
    st = clmm_settle_partial(1000, Q64 // 3, Q64)
    record("MATH-CLMM-006", "partial settle, inexact division holds back 1 unit", {"settle_base": 1000, "tick_ratio": "floor(2^64/3)", "order_ratio": "2^64"}, {"ideal_remaining": 333, "effective_filled": 666, "exact": False}, st, "floor remaining; -1 when inexact")
    st2 = clmm_settle_partial(1000, Q64 // 2, Q64)
    record("MATH-CLMM-006", "partial settle, exact division", {"tick_ratio": "2^63"}, {"ideal_remaining": 500, "effective_filled": 500, "exact": True}, st2, "exact")
    return summary


# ---------------------------------------------------------------------------
# User flows (arithmetic only; LaunchLab and LP-Lock source is not public)
# ---------------------------------------------------------------------------

def check_user_flows() -> dict:
    cpmm_fees = Fraction(150_000_000) * Fraction(25, 10_000) * Fraction(84, 100) * Fraction(10_000, 50_000_000)
    amm_fees = Fraction(150_000_000) * Fraction(22, 10_000) * Fraction(10_000, 30_000_000)
    record("MATH-UFLOW-002", "CPMM 30-day fee income", {"volume": 150_000_000, "tvl": 50_000_000, "stake": 10_000}, "63", str(cpmm_fees), "exact")
    record("MATH-UFLOW-002", "AMM v4 30-day fee income", {"tvl": 30_000_000}, "110", str(amm_fees), "exact")
    cpmm_apr = cpmm_fees / 10_000 * Fraction(365, 30)
    amm_apr = amm_fees / 10_000 * Fraction(365, 30)
    record("MATH-UFLOW-002", "CPMM simple APR", {}, "0.07665", f"{float(cpmm_apr):.5f}", "exact rational 1533/20000")
    record("MATH-UFLOW-002", "AMM v4 simple APR (3 dp of percent)", {}, "13.383", f"{float(amm_apr) * 100:.3f}", "exact rational 803/6000 = 13.38333...%")
    record("MATH-UFLOW-001", "CPMM tier-0 LP share of volume", {"trade_fee_rate": 2500, "protocol": 120_000, "fund": 40_000}, "21/10000", str(Fraction(2500, 1_000_000) * Fraction(1_000_000 - 160_000, 1_000_000)), "exact")
    record("MATH-UFLOW-001", "AMM v4 default LP economic equivalent", {"swap_fee": "25/10000", "pnl": "12/100"}, "11/5000", str(Fraction(25, 10_000) * Fraction(88, 100)), "first-order approximation")
    record("MATH-UFLOW-007", "LaunchLab UI referral shareFeeRate", {"shareFeeRate": 10_000}, "1/100", str(Fraction(10_000, 1_000_000)), "exact")
    record("MATH-AMMV4-005", "fee visualisation: 12% of $2.50", {}, "0.3", str(float(Fraction(25, 10) * Fraction(12, 100))), "exact")
    from datetime import date, timedelta
    start = date(2027, 1, 1) + timedelta(days=180)
    record("MATH-UFLOW-013", "vesting start: 2027-01-01 + 180 days", {}, "2027-06-30", start.isoformat(), "calendar")
    record("MATH-UFLOW-013", "first claim: start + 90 days", {}, "2027-09-28", (start + timedelta(days=90)).isoformat(), "calendar")
    record("MATH-UFLOW-013", "second claim: start + 270 days", {}, "2028-03-26", (start + timedelta(days=270)).isoformat(), "calendar")
    a1, a2 = Fraction(70_000_000 * 90, 365), Fraction(70_000_000 * 270, 365)
    record("MATH-UFLOW-013", "unlocked at 90 days, nearest and floor", {"share": 70_000_000}, [17_260_274, 17_260_273], [round(a1), a1.numerator // a1.denominator], "program rounding not public")
    record("MATH-UFLOW-013", "unlocked at 270 days, nearest and floor", {}, [51_780_822, 51_780_821], [round(a2), a2.numerator // a2.denominator], "program rounding not public")
    record("MATH-UFLOW-013", "second delta is 34,520,548 under either rounding", {}, [34_520_548, 34_520_548], [round(a2) - round(a1), a2.numerator // a2.denominator - a1.numerator // a1.denominator], "difference")
    for spacing, shown in [(1, "0.01"), (10, "0.10"), (60, "0.60"), (120, "1.21")]:
        step = (Decimal("1.0001") ** spacing - 1) * 100
        record("MATH-CLMM-001", f"price step at tick spacing {spacing} (percent, 2 dp)", {"spacing": spacing}, shown, f"{step:.2f}", "1.0001^spacing - 1")
    record("MATH-CPMM-015", "priority fee at 10,000 uLamports/CU for 25,000 CU", {}, 250, ceil_div(10_000 * 25_000, 1_000_000), "ceil(price*limit/1e6)")
    record("MATH-CPMM-015", "CU price at which priority equals the 5,000-lamport base fee", {}, 200_000, 5_000 * 1_000_000 // 25_000, "exact")
    return {"cpmm_apr_exact": str(cpmm_apr), "amm_v4_apr_exact": str(amm_apr)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    summary = {"amm_v4": check_amm_v4(), "cpmm": check_cpmm(), "clmm": check_clmm(), "user_flows": check_user_flows()}
    failed = [r for r in RESULTS if not r["pass"]]
    doc = {
        "generated_by": "scripts/check-devrel-maths.py",
        "date": "2026-11-27",
        "arithmetic": "Python int (arbitrary precision) for every program path; fractions.Fraction or 100-digit decimal for idealised models",
        "sources": {
            "raydium-amm": "9c54069c6bd86d52cd6622705b98c274ee33ba4a",
            "raydium-cp-swap": "3d69122790e97cd6aff24e8ba95940793773f58c",
            "raydium-clmm": "6d7a0f82d2f293c553c69aaf943377367c6c4cc6",
            "raydium-sdk-V2 0.2.85-alpha": "32a184eb0aea15ddbb485e24a1a73d3723fd94d6",
            "raydium-sdk-V2 0.2.87-alpha": "44d856ae7cfd2a25fa3b62724a564502978d7589",
        },
        "not_executed": "No RPC, no transaction, no on-chain simulation. These are ports of public source, not runs of deployed programs.",
        "vector_count": len(RESULTS),
        "failed_count": len(failed),
        "vectors": RESULTS,
        "summary": summary,
    }
    if not args.check:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(doc, indent=2, default=str) + "\n", encoding="utf-8")
        print(f"wrote {OUT}")
    print(f"{len(RESULTS)} vectors, {len(failed)} failed")
    for f in failed:
        print(f"  FAIL {f['entry']} {f['vector']}: expected {f['expected']!r}, got {f['actual']!r}")
    return 1 if (failed and args.check) else 0


if __name__ == "__main__":
    sys.exit(main())

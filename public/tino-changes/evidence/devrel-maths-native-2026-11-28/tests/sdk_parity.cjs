// SDK-vs-program differential tests. Reads the CSVs the Rust *_parity_dump tests wrote
// (program outputs from the real Rust functions) and recomputes each row with the SDK.
// Usage: node sdk_parity.cjs <parity_dir> <sdk_0.2.87_node_modules> <sdk_0.2.85_node_modules>
const fs = require("fs");
const path = require("path");
const [dir, nm87, nm85] = process.argv.slice(2);
const load = (nm, sub = "") => require(path.join(nm, "@raydium-io/raydium-sdk-v2", sub));
const s87 = load(nm87), s85 = load(nm85);
const BN = require(path.join(nm87, "bn.js"));
const Decimal = require(path.join(nm87, "decimal.js"));
const Liq87 = load(nm87, "lib/raydium/liquidity/liquidity.js").default;
const Cpmm87 = load(nm87, "lib/raydium/cpmm/cpmm.js").default;
const Cpmm85 = load(nm85, "lib/raydium/cpmm/cpmm.js").default;
const v87 = load(nm87, "package.json").version, v85 = load(nm85, "package.json").version;

let failures = 0;
const report = (name, ok, detail) => {
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " — " + detail : ""}`);
  if (!ok) failures++;
};
const csv = (f) => {
  const [h, ...rows] = fs.readFileSync(path.join(dir, f), "utf8").trim().split("\n");
  const keys = h.split(",");
  return rows.map((r) => {
    const v = r.split(",");
    return Object.fromEntries(keys.map((k, i) => [k, v[i]]));
  });
};
const b = (x) => new BN(x);
const stub = { logDebug() {}, logInfo() {}, logAndCreateError(m) { throw new Error(m); } };

// ---------------- CPMM CurveCalculator: program vs 0.2.87 and 0.2.85
{
  const rows = csv("cpmm.csv");
  const fields = ["input_amount", "output_amount", "trade_fee", "protocol_fee", "fund_fee", "creator_fee", "new_in", "new_out"];
  const sdkFields = ["inputAmount", "outputAmount", "tradeFee", "protocolFee", "fundFee", "creatorFee", "newInputVaultAmount", "newOutputVaultAmount"];
  for (const [ver, sdk] of [[v87, s87], [v85, s85]]) {
    const stats = { compared: 0, mismatch: 0, mismatchCreatorOnInput: 0, mismatchOther: 0, fundFieldOnly: 0, outShortfallMax: 0n, feeOverMax: 0n, sample: null };
    for (const r of rows) {
      if (r.input_amount === "none") continue;
      const fn = r.mode === "in" ? sdk.CurveCalculator.swapBaseInput : sdk.CurveCalculator.swapBaseOutput;
      let res;
      try {
        res = fn(b(r.amount), b(r.x), b(r.y), b(r.t), b(r.c), b(r.p), b(r.f), r.on_input === "true");
      } catch (e) { stats.mismatch++; continue; }
      stats.compared++;
      const diff = fields.filter((k, i) => res[sdkFields[i]].toString() !== r[k]);
      if (diff.length) {
        stats.mismatch++;
        if (diff.length === 1 && diff[0] === "fund_fee") stats.fundFieldOnly++;
        if (r.on_input === "true" && r.mode === "in") stats.mismatchCreatorOnInput++; else stats.mismatchOther++;
        if (r.mode === "in") {
          const short = BigInt(r.output_amount) - BigInt(res.outputAmount.toString());
          if (short > stats.outShortfallMax) stats.outShortfallMax = short;
          const over = BigInt(res.tradeFee.add(res.creatorFee).toString()) - (BigInt(r.trade_fee) + BigInt(r.creator_fee));
          if (over > stats.feeOverMax) stats.feeOverMax = over;
        }
        if (!stats.sample) stats.sample = { row: r, diff };
      }
    }
    const detail = `${stats.compared} cases, ${stats.mismatch} mismatches (creator-on-input exact-in: ${stats.mismatchCreatorOnInput}, other: ${stats.mismatchOther}, fund_fee-only: ${stats.fundFieldOnly}), max output shortfall ${stats.outShortfallMax}, max extra input fee ${stats.feeOverMax}`;
    report(`CPMM CurveCalculator program parity, SDK ${ver}`, ver === v87 ? stats.mismatch === 0 : true, detail);
    if (stats.sample) console.log("   first mismatch:", JSON.stringify(stats.sample));
  }
}

// ---------------- CPMM computeSwapAmount: creator-fee side and disabled pool (MATH-CPMM-008)
{
  const mk = (feeOn, enable) => ({
    id: "pool", mintA: { address: "A", decimals: 6 }, mintB: { address: "B", decimals: 6 },
    baseReserve: b("1000000000000"), quoteReserve: b("2000000000000"), feeOn, enableCreatorFee: enable,
    configInfo: { tradeFeeRate: b(2500), creatorFeeRate: b(500), protocolFeeRate: b(120000), fundFeeRate: b(40000) },
    version: 7, programId: "x", poolPrice: new Decimal(2),
  });
  // Program: OnlyToken0 (1) charges on input only for 0->1 (A->B); OnlyToken1 (2) only for 1->0.
  const cases = [[s87.FeeOn.OnlyTokenA, "B", true], [s87.FeeOn.OnlyTokenA, "A", false], [s87.FeeOn.OnlyTokenB, "B", false], [s87.FeeOn.OnlyTokenB, "A", true], [s87.FeeOn.BothToken, "B", true]];
  for (const [ver, Mod] of [[v87, Cpmm87], [v85, Cpmm85]]) {
    let wrongSide = 0, disabledCharged = false, err = null;
    for (const [feeOn, outMint, expectInput] of cases) {
      try {
        const r = Mod.prototype.computeSwapAmount.call(stub, { pool: mk(feeOn, true), amountIn: b(1_000_000_000), outputMint: outMint, slippage: 0, swapBaseIn: true });
        const onInput = r.swapResult.newInputVaultAmount.sub(mk(feeOn, true)[outMint === "B" ? "baseReserve" : "quoteReserve"]).toString() !== b(1_000_000_000).sub(r.swapResult.tradeFee).toString();
        if (onInput !== expectInput) wrongSide++;
      } catch (e) { err = e.message; }
    }
    try {
      const r = Mod.prototype.computeSwapAmount.call(stub, { pool: mk(s87.FeeOn.BothToken, false), amountIn: b(1_000_000_000), outputMint: "B", slippage: 0, swapBaseIn: true });
      disabledCharged = !r.swapResult.creatorFee.isZero();
    } catch (e) { err = e.message; }
    const ok = wrongSide === 0 && !disabledCharged && !err;
    report(`CPMM computeSwapAmount fee side + disabled pool, SDK ${ver}`, ver === v87 ? ok : true, err ? `error: ${err}` : `wrong side ${wrongSide}/5, disabled pool charged creator fee: ${disabledCharged}`);
  }
}

// ---------------- AMM v4 Liquidity.computeAmountOut / computeAmountIn vs program (MATH-AMMV4-011)
{
  const rows = csv("ammv4.csv");
  const st = { in: { n: 0, mismatch: 0 }, out: { n: 0, under: 0, over: 0, exact: 0, maxUnder: 0n } };
  for (const r of rows) {
    const poolInfo = { baseReserve: b(r.reserve_in), quoteReserve: b(r.reserve_out), mintA: { address: "A", decimals: 6 }, mintB: { address: "B", decimals: 6 }, feeRate: 0.0025, price: 1, id: "p", version: 4 };
    if (r.mode === "in") {
      const q = Liq87.prototype.computeAmountOut.call(stub, { poolInfo, amountIn: b(r.amount), mintIn: "A", mintOut: "B", slippage: 0 });
      st.in.n++;
      if (q.amountOut.toString() !== r.program) st.in.mismatch++;
    } else {
      const q = Liq87.prototype.computeAmountIn.call(stub, { poolInfo, amountOut: b(r.amount), mintIn: "A", mintOut: "B", slippage: 0 });
      st.out.n++;
      const d = BigInt(r.program) - BigInt(q.amountIn.toString());
      if (d > 0n) { st.out.under++; if (d > st.out.maxUnder) st.out.maxUnder = d; } else if (d < 0n) st.out.over++; else st.out.exact++;
    }
  }
  report(`AMM v4 computeAmountOut = program SwapBaseIn, SDK ${v87}`, st.in.mismatch === 0, `${st.in.n} cases, ${st.in.mismatch} mismatches`);
  console.log(`INFO AMM v4 computeAmountIn vs program SwapBaseOut, SDK ${v87}: ${st.out.n} cases; SDK below program ${st.out.under} (max ${st.out.maxUnder} units), equal ${st.out.exact}, above ${st.out.over}`);
  const one = Liq87.prototype.computeAmountIn.call(stub, { poolInfo: { baseReserve: b(1_000_000_007), quoteReserve: b(999_999_991), mintA: { address: "A", decimals: 6 }, mintB: { address: "B", decimals: 6 }, version: 4 }, amountOut: b(1), mintIn: "A", mintOut: "B", slippage: 0 });
  report("AMM v4 computeAmountIn quotes 1 where program needs 3 (1 unit out)", one.amountIn.toString() === "1", `SDK ${one.amountIn}`);
}

// ---------------- CLMM SwapMathUtil.computeSwap vs program compute_swap (MATH-CLMM-002)
{
  const rows = csv("clmm_step.csv");
  let n = 0, mismatch = 0, sdkThrew = 0, progErr = 0, sample = null;
  for (const r of rows) {
    if (r.sp_next === "err") { progErr++; continue; }
    let q;
    try {
      q = s87.SwapMathUtil.computeSwap(b(r.sp), b(r.tgt), b(r.liq), b(r.amt), Number(r.fee), r.base_input === "true", r.zero_for_one === "true", r.fee_on_input === "true");
    } catch (e) { sdkThrew++; continue; }
    n++;
    const got = [q.sqrtPriceNextX64, q.amountIn, q.amountOut, q.feeAmount].map(String);
    const exp = [r.sp_next, r.amount_in, r.amount_out, r.fee_amount];
    if (got.some((g, i) => g !== exp[i])) { mismatch++; if (!sample) sample = { r, got }; }
  }
  report(`CLMM computeSwap program parity, SDK ${v87}`, mismatch === 0, `${n} cases compared, ${mismatch} mismatches, program errors ${progErr}, SDK threw ${sdkThrew}`);
  if (sample) console.log("   first mismatch:", JSON.stringify(sample));
}

// ---------------- CLMM dynamic fee rate (MATH-CLMM-007)
{
  const rows = csv("clmm_dynfee.csv");
  let n = 0, mismatch = 0, sample = null, threw = 0, minThrowCrossed = Infinity, maxOkCrossed = 0, threwUnclamped = 0;
  for (const r of rows) {
    const crossed = Number(r.va) * Number(r.ts);
    let got;
    try {
      got = s87.SwapState.computeDynamicFeeRate({ data: { volatilityAccumulator: Number(r.va), dynamicFeeControl: Number(r.dfc) }, tickSpacing: Number(r.ts) });
    } catch (e) {
      threw++; minThrowCrossed = Math.min(minThrowCrossed, crossed); if (r.rate !== "100000") threwUnclamped++; continue;
    }
    n++; maxOkCrossed = Math.max(maxOkCrossed, crossed);
    if (String(got) !== r.rate) { mismatch++; if (!sample) sample = { r, got, crossed }; }
  }
  report(`CLMM computeDynamicFeeRate program parity where the SDK returns, SDK ${v87}`, mismatch === 0, `${n} cases returned, ${mismatch} mismatches`);
  if (sample) console.log("   first mismatch:", JSON.stringify(sample));
  report(`CLMM computeDynamicFeeRate never throws, SDK ${v87}`, threw === 0, `threw on ${threw} of ${rows.length} cases; smallest va*tick_spacing that threw ${minThrowCrossed}, largest that returned ${maxOkCrossed}; program rate below the 100_000 cap in ${threwUnclamped} thrown cases`);
}

// ---------------- CLMM fee split (MATH-CLMM-003): program books the LP share to protocol when liquidity = 0
{
  const mkState = (liq) => ({ protocolFee: b(0), fundFee: b(0), lpFee: b(0), feeGrowthGlobalX64: b(0), liquidity: b(liq) });
  const a = mkState(1_000_000_000);
  s87.SwapState.splitFee({ state: a, feeAmount: b(1001), protocolFeeRate: b(120000), fundFeeRate: b(40000) });
  report("CLMM splitFee with liquidity (program 120/40/841)", [a.protocolFee, a.fundFee, a.lpFee].join("/") === "120/40/841", [a.protocolFee, a.fundFee, a.lpFee].join("/"));
  const z = mkState(0);
  s87.SwapState.splitFee({ state: z, feeAmount: b(1001), protocolFeeRate: b(120000), fundFeeRate: b(40000) });
  report("CLMM splitFee with zero liquidity matches program (protocol 961)", z.protocolFee.toString() === "961", `SDK protocol ${z.protocolFee}, lp ${z.lpFee}`);
}

// ---------------- CLMM limit-order settlement (MATH-CLMM-006)
{
  const Q64 = new BN(1).shln(64);
  const order = { settleBase: b(1000), orderPhase: b(0), unfilledRatioX64: Q64, settleOutput: b(0), zeroForOne: true };
  const tick = { orderPhase: b(1), unfilledRatioX64: Q64.divn(3), tick: 0 };
  const p1 = s87.LimitOrderMath.settleFilledOrder({ orderInfo: order, tickInfo: tick });
  report("CLMM settleFilledOrder partial, inexact (program pays output(666) = 666 at tick 0)", p1.toString() === "666", `SDK ${p1}`);
  const p2 = s87.LimitOrderMath.settleFilledOrder({ orderInfo: { ...order, settleOutput: p1 }, tickInfo: { ...tick, orderPhase: b(2) } });
  report("CLMM settleFilledOrder full settle repays the held-back unit", p1.add(p2).toString() === "1000", `SDK ${p1}+${p2}`);
}

// ---------------- Token-2022 transfer fee (MATH-CPMM-009)
{
  const cfg = { transferFeeConfigAuthority: null, withdrawWithheldAuthority: null, withheldAmount: 0n,
    olderTransferFee: { epoch: 0n, maximumFee: 5000n, transferFeeBasisPoints: 100 },
    newerTransferFee: { epoch: 0n, maximumFee: 5000n, transferFeeBasisPoints: 100 } };
  const ep = { epoch: 10 };
  const pre = s87.getTransferAmountFee(b(10001), cfg, ep, false);
  report("Token-2022 exact-input fee on 10,001 at 1% (program 101)", pre.fee.toString() === "101", `SDK fee ${pre.fee}, net ${pre.amount}`);
  const post = s87.getTransferAmountFee(b(9900), cfg, ep, true);
  report("Token-2022 gross-up of 9,900 net at 1% (program fee 100)", post.fee.toString() === "100", `SDK fee ${post.fee}, gross ${post.amount}`);
  const cap = s87.getTransferAmountFee(b(1_000_000), cfg, ep, false);
  report("Token-2022 fee cap 5,000 on 1,000,000", cap.fee.toString() === "5000", `SDK fee ${cap.fee}`);
}

// ---------------- LaunchLab (closed-source program; SDK interface only): MATH-UFLOW-006 / 007
{
  const pool = { virtualA: b("1073000000000000"), virtualB: b("30000000000"), realA: b(0), realB: b(0) };
  const amt = b(1_000_000_000);
  const f1 = s87.FixedPriceCurve.buyExactIn({ poolInfo: pool, amount: amt });
  const f2 = s87.FixedPriceCurve.buyExactIn({ poolInfo: { ...pool, realA: f1, realB: amt }, amount: amt });
  report("LaunchLab FixedPriceCurve: second identical buy gets the same amount (price constant)", f1.eq(f2), `${f1} vs ${f2}`);
  const c1 = s87.LaunchConstantProductCurve.buyExactIn({ poolInfo: pool, amount: amt });
  const c2 = s87.LaunchConstantProductCurve.buyExactIn({ poolInfo: { ...pool, realA: c1, realB: amt }, amount: amt });
  report("LaunchLab constant-product curve: second identical buy gets less (price rises)", c2.lt(c1), `${c1} then ${c2}`);
  const share = s87.Curve.calculateFee({ amount: b(1_000_000_000), feeRate: b(10_000) });
  report("LaunchLab shareFeeRate 10_000 is 1% of the quote amount", share.toString() === "10000000", `fee ${share}`);
}

console.log(failures ? `\n${failures} FAILED` : "\nALL PASS");
process.exit(failures ? 1 : 0);

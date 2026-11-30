#!/usr/bin/env node

"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const repoRoot = path.resolve(process.argv[2] || process.cwd());
const nodeModules = path.resolve(process.argv[3] || path.join(process.cwd(), "node_modules"));
const sdk = require(path.join(nodeModules, "@raydium-io", "raydium-sdk-v2"));
const { PublicKey } = require(path.join(nodeModules, "@solana", "web3.js"));
const spl = require(path.join(nodeModules, "@solana", "spl-token"));
const BN = require(path.join(nodeModules, "bn.js"));
const Decimal = require(path.join(nodeModules, "decimal.js"));
const bs58Module = require(path.join(nodeModules, "bs58"));
const bs58 = bs58Module.default || bs58Module;

const rpcUrl = process.env.RPC_URL;
assert(rpcUrl, "RPC_URL must name the read-only mainnet RPC endpoint");

const referencePath = path.join(repoRoot, "docs", "en", "reference", "program-addresses.mdx");
const reference = fs.readFileSync(referencePath, "utf8");
const cpmmMatch = reference.match(/^\| \*\*CPMM\*\* \([^\n]+?\| `([^`]+)`/m);
assert(cpmmMatch, `CPMM mainnet program ID not found in ${referencePath}`);
const programId = new PublicKey(cpmmMatch[1]);

const poolDiscriminator = crypto.createHash("sha256").update("account:PoolState").digest().subarray(0, 8);
const poolSize = sdk.CpmmPoolInfoLayout.span;
const depositDiscriminator = Buffer.from([242, 35, 198, 137, 82, 225, 242, 182]);
const withdrawDiscriminator = Buffer.from([183, 18, 70, 156, 148, 109, 161, 34]);
const slippage = new sdk.Percent(new BN(1), new BN(100));
let rpcId = 0;

async function rpc(method, params) {
  const response = await fetch(rpcUrl, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: ++rpcId, method, params }),
  });
  assert(response.ok, `${method}: HTTP ${response.status}`);
  const body = await response.json();
  assert(!body.error, `${method}: ${JSON.stringify(body.error)}`);
  return body.result;
}

function decodeRpcAccount(value) {
  if (value === null) return null;
  return {
    data: Buffer.from(value.data[0], "base64"),
    executable: value.executable,
    lamports: value.lamports,
    owner: new PublicKey(value.owner),
    rentEpoch: value.rentEpoch,
  };
}

async function fetchAccounts(keys) {
  const out = new Map();
  for (let index = 0; index < keys.length; index += 100) {
    const chunk = keys.slice(index, index + 100);
    const result = await rpc("getMultipleAccounts", [
      chunk.map((key) => key.toBase58()),
      { commitment: "finalized", encoding: "base64" },
    ]);
    result.value.forEach((value, offset) => out.set(chunk[offset].toBase58(), decodeRpcAccount(value)));
  }
  return out;
}

function validateAndDecodePool(item) {
  assert.equal(item.account.owner, programId.toBase58(), `${item.pubkey}: unexpected pool owner`);
  const data = Buffer.from(item.account.data[0], "base64");
  assert.equal(data.length, poolSize, `${item.pubkey}: unexpected pool size`);
  assert(data.subarray(0, 8).equals(poolDiscriminator), `${item.pubkey}: pool discriminator mismatch`);
  return { id: new PublicKey(item.pubkey), data, decoded: sdk.CpmmPoolInfoLayout.decode(data) };
}

function feeExcludedReserves(pool, vaultA, vaultB) {
  return {
    a: vaultA
      .sub(pool.protocolFeesMintA)
      .sub(pool.fundFeesMintA)
      .sub(pool.creatorFeesMintA),
    b: vaultB
      .sub(pool.protocolFeesMintB)
      .sub(pool.fundFeesMintB)
      .sub(pool.creatorFeesMintB),
  };
}

function tokenAmount(address, accountInfo, tokenProgram, expectedMint) {
  assert(accountInfo.owner.equals(tokenProgram), `${address}: token-program owner mismatch`);
  assert(accountInfo.data.length >= spl.ACCOUNT_SIZE, `${address}: token account is too short`);
  const account = spl.unpackAccount(address, accountInfo, tokenProgram);
  assert(account.mint.equals(expectedMint), `${address}: vault mint mismatch`);
  return new BN(account.amount.toString());
}

function currentTransferFee(feeConfig, epoch) {
  if (!feeConfig) return null;
  const olderEpoch = BigInt(feeConfig.olderTransferFee.epoch);
  const newerEpoch = BigInt(feeConfig.newerTransferFee.epoch);
  const selected = BigInt(epoch) >= newerEpoch && newerEpoch >= olderEpoch
    ? feeConfig.newerTransferFee
    : feeConfig.olderTransferFee;
  return {
    basisPoints: BigInt(selected.transferFeeBasisPoints),
    maximumFee: BigInt(selected.maximumFee),
  };
}

function ceilDiv(value, divisor) {
  return (value + divisor - 1n) / divisor;
}

function forwardTransferFee(gross, feeConfig, epoch) {
  const fee = currentTransferFee(feeConfig, epoch);
  if (!fee || fee.basisPoints === 0n || gross === 0n) return 0n;
  const uncapped = ceilDiv(gross * fee.basisPoints, 10_000n);
  return uncapped < fee.maximumFee ? uncapped : fee.maximumFee;
}

function inverseTransferFee(net, feeConfig, epoch) {
  const fee = currentTransferFee(feeConfig, epoch);
  if (!fee || fee.basisPoints === 0n || net === 0n) return 0n;
  if (fee.basisPoints === 10_000n) return fee.maximumFee;
  const uncapped = ceilDiv(net * fee.basisPoints, 10_000n - fee.basisPoints);
  return uncapped < fee.maximumFee ? uncapped : fee.maximumFee;
}

function proRata(lp, reserve, supply, roundUp) {
  const product = lp * reserve;
  let amount = product / supply;
  if (roundUp && product % supply !== 0n && amount > 0n) amount += 1n;
  return amount;
}

function decodeLiquidityInstruction(transaction, discriminator) {
  const instruction = transaction.instructions.find(
    (candidate) => candidate.programId.equals(programId) && candidate.data.subarray(0, 8).equals(discriminator),
  );
  assert(instruction, `instruction ${discriminator.toString("hex")} not found`);
  assert.equal(instruction.data.length, 32, "unexpected CPMM liquidity instruction length");
  return {
    lp: instruction.data.readBigUInt64LE(8),
    amountA: instruction.data.readBigUInt64LE(16),
    amountB: instruction.data.readBigUInt64LE(24),
  };
}

function apiToken(mint, decimals, program, feeConfig) {
  return sdk.toApiV3Token({
    address: mint.toBase58(),
    decimals,
    programId: program.toBase58(),
    extensions: { feeConfig },
  });
}

function dummyPoolInfo(poolEntry, feeConfigA, feeConfigB) {
  const pool = poolEntry.decoded;
  const mintA = apiToken(pool.mintA, pool.mintDecimalA, pool.mintProgramA, feeConfigA);
  const mintB = apiToken(pool.mintB, pool.mintDecimalB, pool.mintProgramB, feeConfigB);
  const lpMint = apiToken(pool.mintLp, pool.lpDecimals, spl.TOKEN_PROGRAM_ID, undefined);
  return {
    type: "Standard",
    programId: programId.toBase58(),
    id: poolEntry.id.toBase58(),
    mintA,
    mintB,
    price: 0,
    mintAmountA: 0,
    mintAmountB: 0,
    feeRate: 0,
    openTime: pool.openTime.toString(),
    tvl: 0,
    day: {},
    week: {},
    month: {},
    pooltype: [],
    rewardDefaultInfos: [],
    farmUpcomingCount: 0,
    farmOngoingCount: 0,
    farmFinishedCount: 0,
    lpMint,
    lpPrice: 0,
    lpAmount: new Decimal(pool.lpAmount.toString()).div(new Decimal(10).pow(pool.lpDecimals)).toString(),
  };
}

function poolKeys(poolEntry, poolInfo) {
  const pool = poolEntry.decoded;
  return {
    programId: programId.toBase58(),
    id: poolEntry.id.toBase58(),
    mintA: poolInfo.mintA,
    mintB: poolInfo.mintB,
    openTime: pool.openTime.toString(),
    vault: { A: pool.vaultA.toBase58(), B: pool.vaultB.toBase58() },
    authority: sdk.getPdaPoolAuthority(programId).publicKey.toBase58(),
    mintLp: poolInfo.lpMint,
    config: {
      id: pool.configId.toBase58(),
      index: 0,
      protocolFeeRate: 0,
      tradeFeeRate: 0,
      fundFeeRate: 0,
      createPoolFee: "0",
    },
    observationId: pool.observationId.toBase58(),
  };
}

async function findPools() {
  const result = await rpc("getProgramAccounts", [
    programId.toBase58(),
    {
      commitment: "finalized",
      encoding: "base64",
      filters: [
        { dataSize: poolSize },
        { memcmp: { offset: 0, bytes: bs58.encode(poolDiscriminator) } },
      ],
    },
  ]);
  const pools = result.map(validateAndDecodePool).filter(({ decoded }) => !decoded.lpAmount.isZero());
  const splPool = pools.find(({ decoded }) =>
    decoded.mintProgramA.equals(spl.TOKEN_PROGRAM_ID) && decoded.mintProgramB.equals(spl.TOKEN_PROGRAM_ID));
  assert(splPool, "no live CPMM pool with two SPL mints found");

  const token2022Pools = pools.filter(({ decoded }) =>
    decoded.mintProgramA.equals(spl.TOKEN_2022_PROGRAM_ID) || decoded.mintProgramB.equals(spl.TOKEN_2022_PROGRAM_ID));
  const token2022Mints = [...new Map(token2022Pools.flatMap(({ decoded }) => [
    [decoded.mintA.toBase58(), decoded.mintA],
    [decoded.mintB.toBase58(), decoded.mintB],
  ])).values()];
  const mintAccounts = await fetchAccounts(token2022Mints);
  const feeMints = new Set();
  for (const mint of token2022Mints) {
    const account = mintAccounts.get(mint.toBase58());
    if (!account || !account.owner.equals(spl.TOKEN_2022_PROGRAM_ID)) continue;
    const unpacked = spl.unpackMint(mint, account, spl.TOKEN_2022_PROGRAM_ID);
    if (spl.getTransferFeeConfig(unpacked)) feeMints.add(mint.toBase58());
  }
  const transferFeePool = token2022Pools.find(({ decoded }) =>
    feeMints.has(decoded.mintA.toBase58()) || feeMints.has(decoded.mintB.toBase58()));
  return { splPool, transferFeePool, mintAccounts };
}

async function runPool(poolEntry, prefetchedMintAccounts, epochInfo) {
  const pool = poolEntry.decoded;
  const requiredKeys = [poolEntry.id, pool.vaultA, pool.vaultB, pool.mintA, pool.mintB, pool.mintLp];
  const accounts = await fetchAccounts(requiredKeys);
  for (const [key, account] of prefetchedMintAccounts) if (!accounts.has(key)) accounts.set(key, account);
  for (const key of requiredKeys) assert(accounts.get(key.toBase58()), `missing account ${key.toBase58()}`);

  const poolAccount = accounts.get(poolEntry.id.toBase58());
  assert(poolAccount.owner.equals(programId), "pool owner changed between reads");
  assert.equal(poolAccount.data.length, poolSize, "pool size changed between reads");
  assert(poolAccount.data.subarray(0, 8).equals(poolDiscriminator), "pool discriminator changed between reads");
  const vaultAAccount = accounts.get(pool.vaultA.toBase58());
  const vaultBAccount = accounts.get(pool.vaultB.toBase58());
  const mintAAccount = accounts.get(pool.mintA.toBase58());
  const mintBAccount = accounts.get(pool.mintB.toBase58());
  const lpMintAccount = accounts.get(pool.mintLp.toBase58());
  assert(mintAAccount.owner.equals(pool.mintProgramA), "mint A token-program owner mismatch");
  assert(mintBAccount.owner.equals(pool.mintProgramB), "mint B token-program owner mismatch");
  assert(lpMintAccount.owner.equals(spl.TOKEN_PROGRAM_ID), "LP mint token-program owner mismatch");
  assert(mintAAccount.data.length >= spl.MINT_SIZE, "mint A account is too short");
  assert(mintBAccount.data.length >= spl.MINT_SIZE, "mint B account is too short");
  assert(lpMintAccount.data.length >= spl.MINT_SIZE, "LP mint account is too short");
  spl.unpackMint(pool.mintA, mintAAccount, pool.mintProgramA);
  spl.unpackMint(pool.mintB, mintBAccount, pool.mintProgramB);
  spl.unpackMint(pool.mintLp, lpMintAccount, spl.TOKEN_PROGRAM_ID);

  function feeConfigFor(mint, tokenProgram) {
    if (!tokenProgram.equals(spl.TOKEN_2022_PROGRAM_ID)) return undefined;
    const mintAccount = accounts.get(mint.toBase58());
    assert(mintAccount.owner.equals(spl.TOKEN_2022_PROGRAM_ID), "Token-2022 mint owner mismatch");
    const unpacked = spl.unpackMint(mint, mintAccount, spl.TOKEN_2022_PROGRAM_ID);
    const transferFeeConfig = spl.getTransferFeeConfig(unpacked);
    return transferFeeConfig ? sdk.toFeeConfig(transferFeeConfig) : undefined;
  }

  const feeConfigA = feeConfigFor(pool.mintA, pool.mintProgramA);
  const feeConfigB = feeConfigFor(pool.mintB, pool.mintProgramB);
  const info = dummyPoolInfo(poolEntry, feeConfigA, feeConfigB);
  const keys = poolKeys(poolEntry, info);
  const vaultA = tokenAmount(pool.vaultA, vaultAAccount, pool.mintProgramA, pool.mintA);
  const vaultB = tokenAmount(pool.vaultB, vaultBAccount, pool.mintProgramB, pool.mintB);
  const reserves = feeExcludedReserves(pool, vaultA, vaultB);
  assert(reserves.a.gt(new BN(0)) && reserves.b.gt(new BN(0)), "pool has empty fee-excluded reserves");

  const requests = [];
  const connection = {
    rpcEndpoint: "stub://fetched-mainnet-accounts",
    commitment: "finalized",
    async getMultipleAccountsInfo(publicKeys) {
      requests.push({ method: "getMultipleAccountsInfo", keys: publicKeys.map((key) => key.toBase58()) });
      return publicKeys.map((key) => accounts.get(key.toBase58()) || null);
    },
    async getAccountInfo(publicKey) {
      requests.push({ method: "getAccountInfo", key: publicKey.toBase58() });
      return accounts.get(publicKey.toBase58()) || null;
    },
    async getEpochInfo() {
      requests.push({ method: "getEpochInfo" });
      return epochInfo;
    },
  };
  const owner = new PublicKey(crypto.createHash("sha256").update(`cpmm-test-owner:${poolEntry.id}`).digest());
  const raydium = await sdk.Raydium.load({
    connection,
    cluster: "mainnet",
    owner,
    tokenAccounts: [],
    tokenAccountRawInfos: [],
    notSubscribeAccountChange: true,
    disableFeatureCheck: true,
    disableLoadToken: true,
  });
  const userAccount = (mint, tokenProgram) => sdk.getATAAddress(owner, mint, tokenProgram).publicKey;
  raydium.account.getOrCreateTokenAccount = async ({ mint, tokenProgram }) => ({
    account: userAccount(mint, new PublicKey(tokenProgram)),
    instructionParams: undefined,
  });
  raydium.account.getCreatedTokenAccount = async ({ mint }) => userAccount(mint, spl.TOKEN_PROGRAM_ID);
  raydium.account.handleTokenAccount = async ({ mint, tokenAccount }) => ({
    tokenAccount: tokenAccount || userAccount(mint, spl.TOKEN_PROGRAM_ID),
    instructions: [],
    instructionTypes: [],
    signers: [],
  });

  const inputAmount = BN.max ? BN.max(reserves.a.div(new BN(1000)), new BN(10_000)) : reserves.a.div(new BN(1000));
  assert(inputAmount.gt(new BN(0)), "test deposit input rounded to zero");
  const pairQuote = raydium.cpmm.computePairAmount({
    poolInfo: info,
    baseReserve: reserves.a,
    quoteReserve: reserves.b,
    amount: new Decimal(inputAmount.toString()).div(new Decimal(10).pow(pool.mintDecimalA)),
    slippage,
    epochInfo,
    baseIn: true,
  });
  assert(pairQuote.liquidity.gt(new BN(0)), "computePairAmount returned zero liquidity");
  const pairInputGross = BigInt(pairQuote.inputAmountFee.amount.toString());
  const pairInputNet = pairInputGross - forwardTransferFee(pairInputGross, feeConfigA, epochInfo.epoch);
  const expectedPairLp = pairInputNet * BigInt(pool.lpAmount.toString()) / BigInt(reserves.a.toString());
  assert.equal(BigInt(pairQuote.liquidity.toString()), expectedPairLp, "computePairAmount liquidity differs from pro-rata formula");
  const expectedPairNetB = proRata(expectedPairLp, BigInt(reserves.b.toString()), BigInt(pool.lpAmount.toString()), true);
  const expectedPairGrossB = expectedPairNetB + inverseTransferFee(expectedPairNetB, feeConfigB, epochInfo.epoch);
  assert.equal(BigInt(pairQuote.anotherAmount.amount.toString()), expectedPairGrossB, "computePairAmount paired amount differs from pro-rata formula");

  const deposit = await raydium.cpmm.addLiquidity({
    poolInfo: info,
    poolKeys: keys,
    inputAmount,
    baseIn: true,
    slippage,
    txVersion: sdk.TxVersion.LEGACY,
  });
  const depositArgs = decodeLiquidityInstruction(deposit.transaction, depositDiscriminator);
  const depositInputGross = BigInt(inputAmount.toString());
  const depositInputNet = depositInputGross - forwardTransferFee(depositInputGross, feeConfigA, epochInfo.epoch);
  const depositLpBeforeSlippage = (depositInputNet * BigInt(pool.lpAmount.toString()))
    / BigInt(reserves.a.toString());
  const expectedDepositLp = depositLpBeforeSlippage * 99n / 100n;
  assert.equal(depositArgs.lp, expectedDepositLp, "deposit LP amount does not apply 1% slippage reduction");
  const depositNetA = proRata(depositArgs.lp, BigInt(reserves.a.toString()), BigInt(pool.lpAmount.toString()), true);
  const depositNetB = proRata(depositArgs.lp, BigInt(reserves.b.toString()), BigInt(pool.lpAmount.toString()), true);
  const exactDepositMaxA = depositNetA + inverseTransferFee(depositNetA, feeConfigA, epochInfo.epoch);
  const exactDepositMaxB = depositNetB + inverseTransferFee(depositNetB, feeConfigB, epochInfo.epoch);
  assert(depositArgs.amountA >= exactDepositMaxA, "deposit maximum A is below the program requirement");
  assert(depositArgs.amountB >= exactDepositMaxB, "deposit maximum B is below the program requirement");

  const withdrawLp = pool.lpAmount.div(new BN(10_000));
  assert(withdrawLp.gt(new BN(0)), "test withdrawal LP amount rounded to zero");
  const withdraw = await raydium.cpmm.withdrawLiquidity({
    poolInfo: info,
    poolKeys: keys,
    lpAmount: withdrawLp,
    slippage,
    txVersion: sdk.TxVersion.LEGACY,
  });
  const withdrawArgs = decodeLiquidityInstruction(withdraw.transaction, withdrawDiscriminator);
  assert.equal(withdrawArgs.lp, BigInt(withdrawLp.toString()), "withdraw LP amount changed");
  const grossWithdrawA = proRata(withdrawArgs.lp, BigInt(reserves.a.toString()), BigInt(pool.lpAmount.toString()), false);
  const grossWithdrawB = proRata(withdrawArgs.lp, BigInt(reserves.b.toString()), BigInt(pool.lpAmount.toString()), false);
  const slippedWithdrawA = grossWithdrawA * 99n / 100n;
  const slippedWithdrawB = grossWithdrawB * 99n / 100n;
  const exactWithdrawMinA = slippedWithdrawA - forwardTransferFee(slippedWithdrawA, feeConfigA, epochInfo.epoch);
  const exactWithdrawMinB = slippedWithdrawB - forwardTransferFee(slippedWithdrawB, feeConfigB, epochInfo.epoch);
  assert.equal(withdrawArgs.amountA, exactWithdrawMinA, "withdraw minimum A differs from the program formula");
  assert.equal(withdrawArgs.amountB, exactWithdrawMinB, "withdraw minimum B differs from the program formula");

  return {
    pool: poolEntry.id.toBase58(),
    mint_programs: [pool.mintProgramA.toBase58(), pool.mintProgramB.toBase58()],
    transfer_fee_mints: [feeConfigA ? pool.mintA.toBase58() : null, feeConfigB ? pool.mintB.toBase58() : null].filter(Boolean),
    reserves: { token_0: reserves.a.toString(), token_1: reserves.b.toString(), lp_supply: pool.lpAmount.toString() },
    compute_pair_amount: {
      liquidity: pairQuote.liquidity.toString(),
      input_amount: pairQuote.inputAmountFee.amount.toString(),
      paired_amount: pairQuote.anotherAmount.amount.toString(),
      max_paired_amount: pairQuote.maxAnotherAmount.amount.toString(),
      min_paired_amount: pairQuote.minAnotherAmount.amount.toString(),
    },
    deposit: {
      instruction: { lp_token_amount: depositArgs.lp.toString(), maximum_token_0_amount: depositArgs.amountA.toString(), maximum_token_1_amount: depositArgs.amountB.toString() },
      exact_program_bound: { maximum_token_0_amount: exactDepositMaxA.toString(), maximum_token_1_amount: exactDepositMaxB.toString() },
      exact_bound_match: depositArgs.amountA === exactDepositMaxA && depositArgs.amountB === exactDepositMaxB,
      conservative_excess: { token_0: (depositArgs.amountA - exactDepositMaxA).toString(), token_1: (depositArgs.amountB - exactDepositMaxB).toString() },
    },
    withdraw: {
      instruction: { lp_token_amount: withdrawArgs.lp.toString(), minimum_token_0_amount: withdrawArgs.amountA.toString(), minimum_token_1_amount: withdrawArgs.amountB.toString() },
      exact_program_bound: { minimum_token_0_amount: exactWithdrawMinA.toString(), minimum_token_1_amount: exactWithdrawMinB.toString() },
      exact_bound_match: true,
    },
    stub_requests: requests,
  };
}

async function main() {
  const genesisHash = await rpc("getGenesisHash", []);
  assert.equal(genesisHash, "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d", "RPC_URL is not Solana mainnet-beta");
  const epochInfo = await rpc("getEpochInfo", [{ commitment: "finalized" }]);
  const { splPool, transferFeePool, mintAccounts } = await findPools();
  const selected = transferFeePool && transferFeePool.id.equals(splPool.id) ? [splPool] : [splPool, transferFeePool].filter(Boolean);
  const results = [];
  for (const pool of selected) results.push(await runPool(pool, mintAccounts, epochInfo));
  console.log(JSON.stringify({
    checked_at: new Date().toISOString(),
    program_id_source: "docs/en/reference/program-addresses.mdx",
    sdk: "@raydium-io/raydium-sdk-v2@0.2.87-alpha",
    source_commit: "3d69122790e97cd6aff24e8ba95940793773f58c",
    transfer_fee_pool_found: Boolean(transferFeePool),
    pools: results,
  }, null, 2));
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});

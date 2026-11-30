#!/usr/bin/env node

"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const repoRoot = path.resolve(process.argv[2] || process.cwd());
const nodeModules = path.resolve(process.argv[3] || path.join(process.cwd(), "node_modules"));
const { PublicKey } = require(path.join(nodeModules, "@solana", "web3.js"));
const bs58Module = require(path.join(nodeModules, "bs58"));
const bs58 = bs58Module.default || bs58Module;

const rpcUrl = process.env.RPC_URL;
assert(rpcUrl, "RPC_URL must name the read-only mainnet RPC endpoint");

const referencePath = path.join(repoRoot, "docs", "en", "reference", "program-addresses.mdx");
const reference = fs.readFileSync(referencePath, "utf8");
const clmmMatch = reference.match(/^\| \*\*CLMM\*\* \([^\n]+?\| `([^`]+)`/m);
assert(clmmMatch, `CLMM mainnet program ID not found in ${referencePath}`);
const programId = new PublicKey(clmmMatch[1]);

const discriminator = crypto.createHash("sha256").update("account:AmmConfig").digest().subarray(0, 8);
const accountSize = 117;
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

function decodeConfig(item) {
  assert.equal(item.account.owner, programId.toBase58(), `${item.pubkey}: unexpected owner`);
  const data = Buffer.from(item.account.data[0], "base64");
  assert.equal(data.length, accountSize, `${item.pubkey}: unexpected data length`);
  assert(data.subarray(0, 8).equals(discriminator), `${item.pubkey}: discriminator mismatch`);
  return {
    pubkey: item.pubkey,
    index: data.readUInt16LE(9),
    trade_fee_rate: data.readUInt32LE(47),
    tick_spacing: data.readUInt16LE(51),
    protocol_fee_rate: data.readUInt32LE(43),
    fund_fee_rate: data.readUInt32LE(53),
    owner: new PublicKey(data.subarray(11, 43)).toBase58(),
    fund_owner: new PublicKey(data.subarray(61, 93)).toBase58(),
  };
}

async function main() {
  const genesisHash = await rpc("getGenesisHash", []);
  assert.equal(genesisHash, "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d", "RPC_URL is not Solana mainnet-beta");
  const chainResult = await rpc("getProgramAccounts", [
    programId.toBase58(),
    {
      commitment: "finalized",
      encoding: "base64",
      filters: [
        { dataSize: accountSize },
        { memcmp: { offset: 0, bytes: bs58.encode(discriminator) } },
      ],
    },
  ]);
  const configs = chainResult.map(decodeConfig).sort((a, b) => a.index - b.index);
  assert(configs.length > 0, "no CLMM AmmConfig accounts returned");
  assert.equal(new Set(configs.map((row) => row.index)).size, configs.length, "duplicate config index");

  const feeOrder = configs.map((row) => row.trade_fee_rate);
  const orderedByFee = feeOrder.every((rate, index) => index === 0 || feeOrder[index - 1] <= rate);
  const spacingByRate = new Map();
  for (const row of configs) {
    const spacings = spacingByRate.get(row.trade_fee_rate) || new Set();
    spacings.add(row.tick_spacing);
    spacingByRate.set(row.trade_fee_rate, spacings);
  }
  const repeatedRateSpacings = [...spacingByRate.entries()]
    .filter(([, spacings]) => spacings.size > 1)
    .map(([rate, spacings]) => ({ rate, tick_spacings: [...spacings].sort((a, b) => a - b) }));
  const splitExceptions = configs.filter(
    (row) => row.protocol_fee_rate !== 120_000 || row.fund_fee_rate !== 40_000,
  );

  const quarterPercent = configs.filter((row) => row.trade_fee_rate === 2_500);
  assert(quarterPercent.length > 0, "no 0.25% CLMM tier found");
  const lpRates = quarterPercent.map((row) => ({
    index: row.index,
    tick_spacing: row.tick_spacing,
    lp_rate: (row.trade_fee_rate * (1_000_000 - row.protocol_fee_rate - row.fund_fee_rate)) / 1_000_000,
  }));

  const apiResponse = await fetch("https://api-v3.raydium.io/main/clmm-config");
  assert(apiResponse.ok, `CLMM config API: HTTP ${apiResponse.status}`);
  const apiBody = await apiResponse.json();
  const apiRows = Array.isArray(apiBody) ? apiBody : apiBody.data;
  assert(Array.isArray(apiRows), "CLMM config API returned an unexpected shape");
  const apiIndexes = new Set(apiRows.map((row) => Number(row.index ?? row.id)).filter(Number.isInteger));
  const omittedIndexes = configs.map((row) => row.index).filter((index) => !apiIndexes.has(index));
  const chainIndexes = new Set(configs.map((row) => row.index));
  const apiOnlyIndexes = [...apiIndexes].filter((index) => !chainIndexes.has(index)).sort((a, b) => a - b);
  const chainByIndex = new Map(configs.map((row) => [row.index, row]));
  const apiMismatches = apiRows.flatMap((apiRow) => {
    const index = Number(apiRow.index);
    const chainRow = chainByIndex.get(index);
    if (!chainRow) return [];
    const compared = {
      trade_fee_rate: Number(apiRow.tradeFeeRate),
      tick_spacing: Number(apiRow.tickSpacing),
      protocol_fee_rate: Number(apiRow.protocolFeeRate),
      fund_fee_rate: Number(apiRow.fundFeeRate),
    };
    const fields = Object.entries(compared)
      .filter(([field, value]) => chainRow[field] !== value)
      .map(([field, value]) => ({ field, chain: chainRow[field], api: value }));
    return fields.length ? [{ index, fields }] : [];
  });

  console.log(JSON.stringify({
    checked_at: new Date().toISOString(),
    program_id_source: "docs/en/reference/program-addresses.mdx",
    account_size: accountSize,
    discriminator_hex: discriminator.toString("hex"),
    configs,
    indexes_ordered_by_fee: orderedByFee,
    repeated_rate_spacings: repeatedRateSpacings,
    split_exceptions: splitExceptions,
    quarter_percent_lp_rates: lpRates,
    api_indexes: [...apiIndexes].sort((a, b) => a - b),
    api_omitted_indexes: omittedIndexes,
    api_only_indexes: apiOnlyIndexes,
    api_field_mismatches: apiMismatches,
  }, null, 2));

  assert.equal(orderedByFee, false, "config indexes unexpectedly are ordered by fee");
  assert(repeatedRateSpacings.length > 0, "no fee rate appears at multiple tick spacings");
  assert.deepEqual(splitExceptions, [], "one or more configs do not use the 12% / 4% split");
  assert(lpRates.every((row) => row.lp_rate === 2_100), "0.25% LP rate is not 2,100 per 1,000,000");
  assert.deepEqual(apiOnlyIndexes, [], "the API returned one or more indexes absent from chain");
  assert.deepEqual(apiMismatches, [], "the API differs from chain for one or more shared indexes");
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});

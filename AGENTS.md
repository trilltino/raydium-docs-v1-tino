# Documentation project instructions

## About this project

- This is the Raydium documentation set, built on [Mintlify](https://mintlify.com).
- Pages are MDX files with YAML frontmatter; navigation lives in `docs.json`.
- The information architecture, audience model, and chapter map are defined in `ARCHITECTURE.mdx` — consult that before authoring any new page.
- The English tree under `docs/en` is the source of truth. Thirteen locales under `docs/i18n` (`zh`, `zh-Hant`, `ja`, `ko`, `ru`, `es`, `de`, `fr`, `pt`, `tr`, `vi`, `id`, `ar`) mirror it; locale pages that don't exist on disk are auto-redirected to English by rules generated in `docs.json` — see "Multi-language hygiene" below.
- Run `node scripts/dev.mjs` to preview locally (it wraps `mint dev` so **Copy page** works), `mint broken-links` to check links.

## Terminology

- Prefer **CPMM** (constant-product market maker) for the new default pool, not "v5" or "raydium-cp-swap" outside of code references.
- **AMM v4** is the original constant-product + OpenBook pool — always written with the version suffix.
- **CLMM** is the concentrated-liquidity program; positions are NFTs, not LP tokens.
- **Stable AMM** is the StableSwap-style pool program. **It is still a current product** — the docs cover it as a live integration target. Don't add deprecation banners.
- **Farm v6** is the current farm generation; v3/v5 are wind-down only.
- **LaunchLab** is the bonding-curve launch program; the user-facing brand is "LaunchLab", not "launchpad".
- **Perps** are powered by Orderly Network (white-label backend); refer to "Raydium Perps" for the product surface and "Orderly" for the underlying venue.
- Use **liquidity provider** or **LP** for stakers in pools/farms; **trader** for swap users.

## Style preferences

- Apply the style preferences in this file and the contribution standards in [CONTRIBUTION_STANDARDS.md](CONTRIBUTION_STANDARDS.md). Preserve technical meaning, code syntax, and the project conventions in this file.
- Apply the writing rules in the [unslop skill](https://github.com/cursor/plugins/blob/main/pstack/skills/unslop/SKILL.md) to every page, DevRel record and PR draft you write or edit. Spell out arrows, abbreviations and short month names. Use a period or a comma where a dash would go, and use a colon only before a list or an example. These exceptions apply:
  - Keep `—` placeholders in table cells, quoted **Was** text, code and the `docs(scope):` prefix of PR titles as they are.
  - Change only the lines your change adds. Leave upstream lines alone, even when a list then mixes styles.
  - Never change what a math statement means to fix its wording.
- Use active voice and second person ("you").
- Keep sentences concise — one idea per sentence.
- Use sentence case for headings.
- Bold for UI elements: Click **Settings**.
- Code formatting for file names, commands, paths, program IDs, and code references.
- Record the SDK version, program reference, Solana cluster and verification date once in the page or section that introduces the examples. Do not repeat this metadata as comment headers inside code blocks. For Rust excerpts, use the source filename as the code-block title. The current canonical pin is `@raydium-io/raydium-sdk-v2@0.2.88-alpha` (advanced from `0.2.87-alpha` on 2026-12-07; it is also LaunchLab's minimum version from 2026-12-21); if you bump it, run a global search to keep every code-demo page in lock-step, and leave historical changelog entries on the pin they were verified against.

## Cross-reference conventions

- **Program IDs and shared PDAs** live only in `docs/en/reference/program-addresses.mdx`. Other pages link to it; don't restate addresses in prose or in prose tables elsewhere. Source-code links there are limited to publicly-available repos (`raydium-amm`, `raydium-cp-swap`, `raydium-clmm`); the rest of the program family is closed-source — write "source not publicly available" rather than inventing a URL.
  - **Exception — code samples.** A runnable snippet may contain a literal address, because a snippet the reader has to edit before it runs is worse than a duplicated constant. Every such literal must carry a trailing comment pointing at the canonical entry, e.g. `// see reference/program-addresses`, so a rotation can be found by grepping for that comment. Declare it as a named constant at the top of the snippet rather than inlining it at the call site.
  - **Exception — the canonical page itself.** `docs/en/reference/program-addresses.mdx` is where addresses are written out; new addresses go there first, and a page that needs one links to its section.
- **IDL files** live only in the archive at `docs/en/reference/idl/` (pages) and `public/idl/<program>/<version>/` (files). Link IDLs there, never to an external repository. Each program release adds a new, immutable `<version>` directory, a row in that program's version history, and a link from its changelog entry.
- **Error codes** live only in `docs/en/reference/error-codes.mdx`. Instruction pages link to its anchors.
- **Math definitions** live in `docs/en/algorithms/`. Per-product `math.mdx` pages give the product-specific instantiation and link back.
- **API endpoints** live in `docs/en/api-reference/openapi/*.yaml`. Don't restate request/response shapes in narrative pages; link to the endpoint.

## Multi-language hygiene

If you add, remove, or rename any English page — or translate a previously-missing locale page — run:

```bash
python3 scripts/sync-locales.py
```

The script mirrors the English nav into every locale, prunes references to locale files that don't exist, and emits per-locale fallback redirects so direct URL visits to untranslated pages land on English instead of 404'ing. Re-runs are idempotent; CI runs `--check` to block merges that forget this step. See `CONTRIBUTING.md` § "Keeping locales in sync" for the full workflow.

## Content boundaries

The following are explicitly out of scope (see `ARCHITECTURE.mdx` § "What is explicitly out of scope"):

- Trading strategy or market advice.
- Token-price predictions.
- Detailed tokenomics modeling beyond what is needed to read the code.
- Internal runbooks containing secrets or admin procedures.

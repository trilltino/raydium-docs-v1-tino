# `scripts/`

Tooling for the Raydium docs repo. Currently:

- [`generate-upstream-diff.py`](./generate-upstream-diff.py) compares tracked documentation and project setup with upstream, records path moves, and writes a normalized review patch under `public/tino-changes`. Run `py scripts/generate-upstream-diff.py --upstream-ref upstream/main --working-tree` after updating the [DevRel Edits pages](../docs/en/resources/devrel-edits/). If you add a page there, add it to the `EXCLUDED` set too, because these pages are fork-only.
- [`highlight-upstream-diff.py`](./highlight-upstream-diff.py) highlights in yellow every line of `docs/en` and `docs/i18n` that this checkout changed from upstream. A line counts as changed when it matches neither the base commit recorded in `public/tino-changes/upstream-diff.json` nor `upstream/main`. It wraps changed text in `<span className="updiff">`, lists changed code lines in the fence's `highlight={...}`, marks changed titles and descriptions, puts a note on pages upstream does not have, and adds the matching CSS block to `style.css`. Run `py scripts/highlight-upstream-diff.py` to add or refresh the highlights, `--report` to list them without writing, and `--strip` to remove them and the CSS block. Re-run it after you edit a page. Strip the highlights before you copy page text into an upstream PR.
- [`measure-amm-v4.py`](./measure-amm-v4.py) samples live mainnet transactions and pool accounts, and writes the evidence behind the measured AMM v4 figures (compute units, v1 versus V2 swap use, router behaviour and pool fees) under `public/tino-changes/evidence/`. Run `py scripts/measure-amm-v4.py` and cite the folder it writes. For Triton or another authenticated RPC, pass `--rpc-url`, `--rpc-label "Triton One mainnet RPC"`, and `--rpc-token-prompt`. The token prompt does not write the credential to shell history or evidence files.
- [`deploy-vps.py`](./deploy-vps.py) deploys a commit to the review site on the Hetzner VPS (https://docs-review.178-104-55-19.sslip.io), the same way the XFChess website is deployed: it archives the site files of the commit, uploads them over SSH with `~/.ssh/xfchess_vps` to `/srv/docs-preview`, syncs them into the folder the `docs-preview` container serves with `mint dev`, and restarts the container. Commit first, then run `py scripts/deploy-vps.py`. Add `--dry-run` to see the steps, or `--ref <commit>` to deploy or roll back to another commit.
- [`check-clmm-seed-index.mjs`](./check-clmm-seed-index.mjs) runs the SDK's `createCustomizablePoolV2` against a stubbed RPC and records which `seed_index` it puts in the instruction when none, some, 99 or all 100 of indexes 1–100 are taken, and with `forerunCreate`. It also counts seed indexes in the 2026-11-22 mainnet pool sample. Install `@raydium-io/raydium-sdk-v2@0.2.85-alpha` in an empty directory outside the repo, then run `node scripts/check-clmm-seed-index.mjs --deps <that directory>`. It writes `public/tino-changes/evidence/clmm-seed-index-<date>/result.json`.
- [`check-devrel-maths.py`](./check-devrel-maths.py) recomputes the math and fee corrections in the DevRel records with exact integer ports of the pinned AMM v4, CPMM and CLMM source (and the SDK quote helpers they are compared with), and writes `public/tino-changes/evidence/devrel-maths-audit-2026-11-27/vectors.json`. `--check` exits 1 if any vector fails. It reads nothing from the network.
- [`build-devrel-math-page.py`](./build-devrel-math-page.py) builds `docs/en/resources/devrel-edits/math-and-fee-corrections.mdx` and its `manifest.json` from the entry analysis in the script, the vectors file and git history. Each entry's Was and Now sections are read from git and from disk, never retyped. Run it after `check-devrel-maths.py`, and again whenever a quoted page changes.
- [`dev.mjs`](./dev.mjs) runs the local preview. It starts `mint dev` on an internal port behind a small proxy that maps `<page>.md` to `/_markdown/<page>`, so the **Copy page** and **View as Markdown** buttons work. Plain `mint dev` answers those URLs with a 404. Run `node scripts/dev.mjs` (default port 3000) or `node scripts/dev.mjs --port 4317`; other `mint dev` flags are passed through.
- [`translate.py`](./translate.py) — batch translator that turns the English source tree into locale-specific MDX, page by page, via the Anthropic API.

## `translate.py` — batch translator

Walks the English source under `docs/en` and writes translated files under each target locale in `docs/i18n` (`docs/i18n/zh/`, `docs/i18n/zh-Hant/`, `docs/i18n/ja/`, `docs/i18n/ko/`, `docs/i18n/ru/`, `docs/i18n/es/`, `docs/i18n/de/`, `docs/i18n/fr/`, etc.).

It preserves frontmatter keys, code fences, JSX components, internal-link structure, Solana program IDs and account/instruction names. It rewrites internal `/docs/en/<path>` links to `/docs/i18n/<locale>/<path>` and inserts the AI-translation banner at the top of every translated page.

### Setup

```bash
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...
```

### Translate everything

```bash
python3 scripts/translate.py
```

This translates every English page into all 13 locales. With the default model (`claude-haiku-5-5`) and concurrency of 8, a full run takes well under an hour; long pages are sent in several chunks, so they take proportionally longer.

By default it **skips** any target file that is no longer a stub — i.e. anything someone has hand-translated or hand-edited. Re-running is safe; only stubs get touched.

### Translate just one locale

```bash
python3 scripts/translate.py --locales ja
```

### Translate just a few pages

```bash
python3 scripts/translate.py \
  --paths docs/en/products/cpmm/overview.mdx,docs/en/products/clmm/overview.mdx \
  --locales zh,zh-Hant
```

### Force overwrite (replace existing translations)

```bash
python3 scripts/translate.py --overwrite
```

Useful after upstream English edits that should propagate to all locales.

### Check existing translations (no API calls)

```bash
python3 scripts/translate.py --check            # broken pages only; exits 1 if any
python3 scripts/translate.py --check --verbose  # also list pages that are out of date with English
```

"Broken" means the page will not build or is visibly cut off: frontmatter that does not parse (e.g. `« »` used as quotes), unbalanced JSX tags, a repetition loop, or missing trailing sections. "Out of date" means the English was edited after the page was translated.

Long pages are translated section by section (split on `##` headings, ~12k characters per request). Any response that stops on `max_tokens` or loses a heading, code fence or JSX tag is retried, and after three failures the target file is left untouched — so a failed run never writes a half-translated page.

### Dry run

```bash
python3 scripts/translate.py --dry-run
```

Lists every (locale, page) job and what would happen to it. No API calls, no disk writes.

### Other knobs

- `--model claude-sonnet-5-5` — pick a different model (default: `claude-haiku-5-5`).
- `--concurrency 16` — more in-flight requests.

### Log

Every run appends to `scripts/translate.log` with timestamp, locales, page count, model, and per-job status. Useful for spotting which pages errored so you can re-run them.

### What gets translated vs. preserved

**Translated:** prose, headings (when not code identifiers), markdown link visible text, JSX `title=` and `description=` props when they're user-facing strings, table cell text, alt text, frontmatter `title` and `description`.

**Not translated:** code fences, inline code, frontmatter keys (other than title/description), JSX prop names, JSX prop values that look like URLs/identifiers/icons, Solana addresses, PDA names, instruction/account/struct names, math expressions.

**Internal-link rewriting:** `[X](/docs/en/foo)` becomes `[X-translated](/docs/i18n/<locale>/foo)`. Anchor-only and external links untouched. Already-localized links untouched.

### When to re-run

- You added a new English page → run with `--paths <new-page-path>`.
- You substantially edited an existing English page → run with `--overwrite --paths <edited-page>`.
- Anthropic releases a new model and you want fresher translations → run with `--overwrite --model <new-model>`.
- Hand-translation by a community contributor → no action; the script will skip it on subsequent runs.

### Cost ballpark

A typical Raydium docs page is ~400 lines / ~12 KB. Cost scales with pages × locales and with the model you pick; see the [Claude pricing page](https://platform.claude.com/docs/en/about-claude/pricing) for current rates. Translate only the pages you changed (`--paths`) rather than the whole corpus whenever you can.

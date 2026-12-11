#!/usr/bin/env python3
"""Bring upstream's newer commits into this fork without losing the fork's own edits.

Run from any directory:
    py scripts/sync-upstream.py --check     # test the path rewrite on every page; write nothing
    py scripts/sync-upstream.py --report    # list what a sync would do; write nothing
    py scripts/sync-upstream.py             # apply it

Upstream keeps English pages at its root and each locale under `<locale>/`. This fork
keeps them under `docs/en/` and `docs/i18n/<locale>/`, and its links carry the same
prefixes. So a plain `git merge` cannot apply upstream's commits here.

For every file upstream changed between `--from` (default: `upstream_commit` in
public/tino-changes/upstream-diff.json) and `--to` (default: upstream/main):
- Pages: three-way merge of the fork's page (yellow highlight markup removed), with
  upstream's old and new versions rewritten to fork paths and links. Lines the fork
  never changed take upstream's update. Lines both sides changed are left as conflict
  markers for a person to resolve.
- New upstream files: written at the fork path (pages get the link rewrite).
- Files upstream deleted: deleted only when the fork never changed them.
- `docs.json` and root files outside the page tree (AGENTS.md, ARCHITECTURE.mdx) are
  listed for a person to merge, because the fork restructured them.

After a sync: resolve any conflicts, run `py scripts/sync-locales.py`,
`py scripts/generate-upstream-diff.py --upstream-ref upstream/main --working-tree`
(records the new upstream base) and `py scripts/highlight-upstream-diff.py`.
"""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ('ar', 'de', 'es', 'fr', 'id', 'ja', 'ko', 'pt', 'ru', 'tr', 'vi', 'zh-Hant', 'zh')
MANUAL = {'docs.json', 'AGENTS.md', 'ARCHITECTURE.mdx'}
SKIP_PREFIXES = ('docs/en/resources/devrel-edits/',)
TEXT_SUFFIXES = ('.mdx', '.md')

_spec = importlib.util.spec_from_file_location('highlight', ROOT / 'scripts' / 'highlight-upstream-diff.py')
highlight = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(highlight)


def git(*args, data=None, check=True):
    result = subprocess.run(['git', *args], cwd=ROOT, input=data, capture_output=True)
    if check and result.returncode:
        sys.exit(result.stderr.decode(errors='replace'))
    return result.stdout


def show(ref, path):
    result = subprocess.run(['git', 'show', f'{ref}:{path}'], cwd=ROOT, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def top_dirs():
    return sorted((p.stem if p.is_file() else p.name) for p in (ROOT / 'docs' / 'en').iterdir())


TOPS = top_dirs()
LOCALE_LINK = re.compile(r'(\]\(|=")/((?:' + '|'.join(re.escape(l) for l in LOCALES) + r')(?=[/#)"?]))')
ENGLISH_LINK = re.compile(r'(\]\(|=")/((?:' + '|'.join(re.escape(t) for t in TOPS) + r')(?=[/#)"?]))')


def to_fork_text(text):
    """Upstream page text -> fork page text: prefix doc links with docs/en/ or docs/i18n/."""
    text = LOCALE_LINK.sub(r'\1/docs/i18n/\2', text)
    return ENGLISH_LINK.sub(r'\1/docs/en/\2', text)


def to_upstream_text(text):
    return text.replace('docs/en/', '').replace('docs/i18n/', '')


def fork_path(path):
    first = path.split('/', 1)[0]
    if first in LOCALES:
        return 'docs/i18n/' + path
    if first in TOPS or Path(first).stem in TOPS:
        return 'docs/en/' + path
    return path


def is_page(path):
    return path.startswith(('docs/en/', 'docs/i18n/')) and path.endswith(TEXT_SUFFIXES)


def read_fork(path):
    file = ROOT / path
    if not file.exists():
        return None
    text = file.read_bytes().decode('utf-8').replace('\r\n', '\n')
    return highlight.strip(text) if is_page(path) else text


def write_fork(path, text):
    file = ROOT / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode('utf-8'))


def merge3(ours, base, theirs):
    """git merge-file on three texts. Returns (text, conflict_count)."""
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for name, text in (('fork', ours), ('base', base), ('upstream', theirs)):
            file = Path(tmp) / name
            file.write_bytes(text.encode('utf-8'))
            names.append(str(file))
        result = subprocess.run(
            ['git', 'merge-file', '-p', '-L', 'fork', '-L', 'upstream base', '-L', 'upstream', *names],
            capture_output=True)
        if result.returncode < 0 or result.returncode > 127:
            sys.exit(result.stderr.decode(errors='replace'))
        return result.stdout.decode('utf-8'), result.returncode


def check():
    """Every fork page the fork never edited must survive a round trip through upstream form."""
    files = [p for p in git('ls-files', '-z', 'docs').decode().split('\0')
             if is_page(p) and not p.startswith(SKIP_PREFIXES)]
    bad = 0
    for path in files:
        text = read_fork(path)
        back = to_fork_text(to_upstream_text(text))
        if back != text:
            bad += 1
            if bad <= 15:
                for a, b in zip(text.split('\n'), back.split('\n')):
                    if a != b:
                        print(f'{path}\n  fork: {a[:200]}\n  back: {b[:200]}')
                        break
    print(f'{len(files)} pages checked, {bad} do not round-trip')
    return bad == 0


def sync(old, new, write):
    changes = git('diff', '--no-renames', '--name-status', '-z', old, new).decode().split('\0')
    entries = [(changes[i], changes[i + 1]) for i in range(0, len(changes) - 1, 2)]
    summary = {k: [] for k in ('updated', 'already', 'added', 'deleted', 'conflict', 'manual', 'kept')}
    for status, path in entries:
        target = fork_path(path)
        if path in MANUAL or target.startswith(SKIP_PREFIXES):
            summary['manual'].append(target)
            continue
        base_raw, new_raw = show(old, path), show(new, path)
        page = is_page(target)
        if not page and not target.endswith(TEXT_SUFFIXES):
            # Data files (IDLs and the like) are copied byte for byte.
            current = (ROOT / target).read_bytes() if (ROOT / target).exists() else None
            if status == 'D':
                if current is not None and current == base_raw:
                    summary['deleted'].append(target)
                    if write:
                        (ROOT / target).unlink()
                elif current is not None:
                    summary['kept'].append(target)
            elif current == new_raw:
                summary['already'].append(target)
            elif current is None or current == base_raw:
                summary['added' if current is None else 'updated'].append(target)
                if write:
                    (ROOT / target).parent.mkdir(parents=True, exist_ok=True)
                    (ROOT / target).write_bytes(new_raw)
            else:
                summary['conflict'].append(target + '  (binary or data file changed on both sides)')
            continue

        convert = to_fork_text if page else (lambda t: t)
        base = convert(base_raw.decode('utf-8').replace('\r\n', '\n')) if base_raw is not None else None
        theirs = convert(new_raw.decode('utf-8').replace('\r\n', '\n')) if new_raw is not None else None
        ours = read_fork(target)
        if status == 'D':
            if ours is not None and ours == base:
                summary['deleted'].append(target)
                if write:
                    (ROOT / target).unlink()
            elif ours is not None:
                summary['kept'].append(target + '  (upstream deleted it; the fork changed it)')
            continue
        if ours == theirs:
            summary['already'].append(target)
            continue
        if ours is None:
            summary['added'].append(target)
            if write:
                write_fork(target, theirs)
            continue
        merged, conflicts = merge3(ours, base if base is not None else '', theirs)
        if conflicts:
            summary['conflict'].append(f'{target}  ({conflicts} conflict(s))')
        else:
            summary['updated'].append(target)
        if write:
            write_fork(target, merged)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--from', dest='old', help='upstream commit the fork last synced with')
    parser.add_argument('--to', dest='new', default='upstream/main')
    parser.add_argument('--check', action='store_true', help='test the link rewrite and stop')
    parser.add_argument('--report', action='store_true', help='list the changes without writing')
    args = parser.parse_args()
    if args.check:
        sys.exit(0 if check() else 1)
    old = args.old or json.loads((ROOT / 'public/tino-changes/upstream-diff.json').read_text())['upstream_commit']
    new = git('rev-parse', args.new).decode().strip()
    print(f'Upstream {old[:8]} -> {new[:8]}')
    summary = sync(old, new, write=not args.report)
    for key, paths in summary.items():
        if paths:
            print(f'\n{key} ({len(paths)}):')
            for path in paths:
                print('  ' + path)


if __name__ == '__main__':
    main()

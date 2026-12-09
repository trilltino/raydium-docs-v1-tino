#!/usr/bin/env python3
"""Highlight in yellow every line of the docs that this checkout changed from upstream.

Run from any directory:
    py scripts/highlight-upstream-diff.py            # add or refresh the highlights
    py scripts/highlight-upstream-diff.py --report   # list what would be highlighted; write nothing
    py scripts/highlight-upstream-diff.py --strip    # remove every highlight and the CSS block

A line counts as changed when it matches neither upstream's recorded base commit
(`upstream_commit` in public/tino-changes/upstream-diff.json) nor the current
upstream/main. So upstream's newer commits that this checkout has not taken do not
show as changes, and upstream text this checkout has taken is not highlighted.
Paths and links are compared without the `docs/en/` and `docs/i18n/` prefixes.

How each kind of change is marked:
- Prose, list items, headings, quotes and image lines: the line's content is wrapped
  in `<span className="updiff">`. A paragraph or list item that runs over several
  lines is wrapped as one unit, so links and bold text are not split.
- Table rows: only the cells that changed are wrapped.
- Lines of custom HTML (the homepage): only the text that changed is wrapped.
- Code blocks: the changed lines are listed in the fence's `highlight={...}` attribute.
  When only the fence's title or language changed, a hidden
  `<span className="updiff-codetitle" />` before the block lets the CSS outline it
  and colour its title.
- Frontmatter `title` and `description`: a hidden `<span className="updiff-meta">`
  after the frontmatter lets the CSS colour the page title or description.
- Pages upstream does not have: a yellow note under the title.
`docs/en/resources/devrel-edits/` is skipped, because those pages are the change
records themselves. Removed upstream text cannot be highlighted; --report counts it.

The script owns `updiff` markup and every `highlight={...}` on a code fence, and
removes both before it compares, so re-running it is safe after you edit a page.
Every page is checked to strip back to its exact original before it is written.
"""

import argparse
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SCOPES = ('docs/en/', 'docs/i18n/')
EXCLUDED_PREFIXES = ('docs/en/resources/devrel-edits/',)
STYLE = ROOT / 'style.css'

OPEN = '<span className="updiff">'
CLOSE = '</span>'
META_RE = re.compile(r'^<span className="updiff-meta" data-fields="[a-z ]+" />$')
CODETITLE = '<span className="updiff-codetitle" />'
CODETITLE_RE = re.compile(r'^\s*' + re.escape(CODETITLE) + '$')
PAGE_LINE = '<div className="updiff-page">This page is new. Upstream has no page at this path.</div>'
FENCE_RE = re.compile(r'^(\s*)(`{3,}|~{3,})(.*)$')
FENCE_HL_RE = re.compile(r' highlight=\{[0-9,\-]*\}')
LIST_RE = re.compile(r'^(\s*(?:>\s?)*\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?)(\S.*)$')
QUOTE_RE = re.compile(r'^(\s*(?:>\s?)+)(\S.*)$')
HEADING_RE = re.compile(r'^(\s*#{1,6}\s+)(\S.*)$')

CSS_START = '/* updiff:start. Written by scripts/highlight-upstream-diff.py; --strip removes this block. */'
CSS_END = '/* updiff:end */'
CSS = CSS_START + '''
.updiff {
  background-color: #ffe94d;
  color: #1c1917 !important;
  border-radius: 2px;
  padding: 0 2px;
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
}
.updiff a, .updiff strong, .updiff em, .updiff code, .updiff span {
  color: #1c1917 !important;
}
.updiff a {
  border-bottom-color: #1c1917 !important;
}
.updiff code {
  background-color: rgba(0, 0, 0, 0.08) !important;
  border-color: rgba(0, 0, 0, 0.18) !important;
}
.updiff:has(img) {
  display: inline-block;
  padding: 6px;
}
td:has(> .updiff), th:has(> .updiff) {
  background-color: #ffe94d;
}
pre.shiki .line.line-highlight,
pre.shiki .line.line-highlight::before,
pre.shiki .line.line-highlight::after {
  background-color: rgba(255, 221, 0, 0.32) !important;
}
pre.shiki .line.line-highlight::before {
  box-shadow: inset 3px 0 0 #ffd400;
}
.updiff-meta, .updiff-codetitle {
  display: none;
}
.updiff-codetitle + .code-block {
  border-color: #ffd400 !important;
  box-shadow: 0 0 0 2px #ffd400;
}
.updiff-codetitle + .code-block [data-component-part="code-block-header-filename"] > span {
  background-color: #ffe94d;
  color: #1c1917 !important;
  border-radius: 2px;
  padding: 0 4px;
}
html:has(.updiff-meta[data-fields~="title"]) #page-title,
html:has(.updiff-meta[data-fields~="description"]) #header > .prose > p {
  background-color: #ffe94d;
  color: #1c1917 !important;
  border-radius: 2px;
  padding: 0 4px;
  width: fit-content;
}
.updiff-page {
  background-color: #ffe94d;
  color: #1c1917;
  border-radius: 0.5rem;
  padding: 0.5rem 0.75rem;
  margin-bottom: 1.5rem;
  font-weight: 500;
}
''' + CSS_END


def git(*args, data=None):
    return subprocess.run(['git', *args], cwd=ROOT, input=data, capture_output=True, check=True).stdout


def tree(ref):
    entries = {}
    for item in git('ls-tree', '-rz', ref).split(b'\0'):
        if item:
            info, path = item.split(b'\t', 1)
            _, kind, sha = info.decode().split()
            if kind == 'blob' and path.endswith(b'.mdx'):
                entries[path.decode('utf-8')] = sha
    return entries


def blobs(shas):
    ordered = sorted(set(shas))
    if not ordered:
        return {}
    output = git('cat-file', '--batch', data=('\n'.join(ordered) + '\n').encode())
    result, offset = {}, 0
    for expected in ordered:
        end = output.index(b'\n', offset)
        sha, _, size = output[offset:end].decode().split()
        assert sha == expected
        offset = end + 1
        result[sha] = output[offset:offset + int(size)].decode('utf-8', 'replace')
        offset += int(size) + 1
    return result


def norm(line):
    return line.replace('docs/en/', '').replace('docs/i18n/', '').rstrip()


# ---------------------------------------------------------------- stripping

SPAN_OPEN_RE = re.compile(r'<span\b[^>]*?(/?)>')


def strip_spans(text):
    while True:
        start = text.find(OPEN)
        if start < 0:
            return text
        depth, pos = 1, start + len(OPEN)
        while depth:
            next_open = SPAN_OPEN_RE.search(text, pos)
            next_close = text.find(CLOSE, pos)
            if next_close < 0:
                raise ValueError('unbalanced updiff span')
            if next_open and next_open.start() < next_close:
                if not next_open.group(1):
                    depth += 1
                pos = next_open.end()
            else:
                depth -= 1
                pos = next_close + len(CLOSE)
        end = pos - len(CLOSE)
        text = text[:start] + text[start + len(OPEN):end] + text[pos:]


def strip(text):
    lines = text.split('\n')
    out, skip_blank = [], False
    for line in lines:
        if CODETITLE_RE.match(line):
            if out and out[-1] == '':
                out.pop()
            skip_blank = True
            continue
        if META_RE.match(line) or line == PAGE_LINE:
            skip_blank = True
            continue
        if skip_blank:
            skip_blank = False
            if line == '':
                continue
        match = FENCE_RE.match(line)
        if match:
            line = FENCE_HL_RE.sub('', line)
        out.append(line)
    return strip_spans('\n'.join(out))


# ---------------------------------------------------------------- comparison

def alignment(fork, upstream):
    """Fork lines that differ from upstream, fork index -> paired upstream line, and removed upstream lines."""
    if upstream is None:
        return set(range(len(fork))), {}, []
    matcher = difflib.SequenceMatcher(None, upstream, fork, autojunk=False)
    changed, pairs, removed = set(), {}, []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        changed.update(range(j1, j2))
        if tag == 'replace':
            for k in range(min(i2 - i1, j2 - j1)):
                pairs[j1 + k] = upstream[i1 + k]
        removed.extend(upstream[i1 + (j2 - j1):i2] if tag == 'replace' else upstream[i1:i2] if tag == 'delete' else [])
    return changed, pairs, removed


def table_cells(line):
    """Split a table row into (prefix, [cell, ...], suffix), cells with their padding."""
    body = line.strip()
    lead = line[:len(line) - len(line.lstrip())]
    trail = line[len(line.rstrip()):]
    if not body.startswith('|'):
        return None
    parts, current, i = [], '', 1
    while i < len(body):
        ch = body[i]
        if ch == '\\' and i + 1 < len(body):
            current += body[i:i + 2]
            i += 2
            continue
        if ch == '|':
            parts.append(current)
            current = ''
        else:
            current += ch
        i += 1
    closed = body.endswith('|') and not body.endswith('\\|')
    if not closed:
        parts.append(current)
    return lead + '|', parts, ('|' if closed else '') + trail


def html_segments(line):
    """Split a line of HTML/JSX into ('tag'|'text'|'expr', text) segments."""
    segments, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch == '<' and i + 1 < n and (line[i + 1].isalpha() or line[i + 1] in '/!'):
            j, quote, depth = i + 1, None, 0
            while j < n:
                c = line[j]
                if quote:
                    if c == quote:
                        quote = None
                elif c in '"\'`':
                    quote = c
                elif c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                elif c == '>' and depth == 0:
                    break
                j += 1
            segments.append(('tag', line[i:j + 1]))
            i = j + 1
        elif ch == '{':
            j, quote, depth = i, None, 0
            while j < n:
                c = line[j]
                if quote:
                    if c == '\\':
                        j += 1
                    elif c == quote:
                        quote = None
                elif c in '"\'`':
                    quote = c
                elif c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            segments.append(('expr', line[i:j + 1]))
            i = j + 1
        else:
            j = i
            while j < n and not (line[j] == '{' or (line[j] == '<' and j + 1 < n and (line[j + 1].isalpha() or line[j + 1] in '/!'))):
                j += 1
            segments.append(('text', line[i:j]))
            i = j
    return segments


def content_segments(segments):
    return [k for k, (kind, text) in enumerate(segments)
            if (kind == 'text' and text.strip()) or (kind == 'expr' and not text.startswith('{/*'))]


def wrap(text):
    core = text.strip()
    if not core:
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return lead + OPEN + core + CLOSE + trail


# ---------------------------------------------------------------- marking

def mark_page(lines, changed, pair_sets, notes, rel):
    """Return the marked lines. pair_sets is a list of {fork index: upstream line} per ref."""
    out = list(lines)
    n = len(lines)
    meta_fields = []
    front_end = frontmatter_end(lines)
    for j in range(1, max(front_end, 0)):
        if j in changed:
            key = lines[j].split(':', 1)[0].strip()
            if key in ('title', 'description'):
                meta_fields.append(key)
            elif lines[j].strip():
                notes['unmarked'].append(f'{rel}:{j + 1} frontmatter {key}')
    i = front_end + 1

    fence = None
    math = False
    code_group = False
    title_marks = []
    while i < n:
        line = lines[i]
        stripped = line.strip()
        fence_match = FENCE_RE.match(line)
        if fence:
            open_idx, marker, lang = fence
            if fence_match and fence_match.group(2)[0] == marker[0] and len(fence_match.group(2)) >= len(marker) and not fence_match.group(3).strip():
                hl = [k - open_idx for k in range(open_idx + 1, i) if k in changed]
                header_changed = (open_idx in changed and len(hl) < i - open_idx - 1
                                  and not any(pairs.get(open_idx) == norm(lines[open_idx]) for pairs in pair_sets))
                if header_changed:
                    # The fence's title or language changed: outline the block and colour its title.
                    if code_group:
                        notes['unmarked'].append(f'{rel}:{open_idx + 1} code title inside a code group')
                    else:
                        title_marks.append(open_idx)
                        notes['codetitle'] += 1
                if hl:
                    if lang == 'mermaid':
                        notes['unmarked'].append(f'{rel}:{open_idx + 1} mermaid diagram ({len(hl)} lines)')
                    else:
                        ranges, start = [], hl[0]
                        for a, b in zip(hl, hl[1:] + [None]):
                            if b != a + 1:
                                ranges.append(str(start) if start == a else f'{start}-{a}')
                                start = b
                        out[open_idx] = lines[open_idx].rstrip() + ' highlight={' + ','.join(ranges) + '}'
                        notes['code'] += len(hl)
                fence = None
            i += 1
            continue
        if fence_match:
            lang = fence_match.group(3).strip().split(' ')[0] if fence_match.group(3).strip() else ''
            fence = (i, fence_match.group(2), lang)
            i += 1
            continue
        if re.match(r'^<(CodeGroup|RequestExample|ResponseExample)\b', stripped):
            code_group = True
        elif re.match(r'^</(CodeGroup|RequestExample|ResponseExample)>', stripped):
            code_group = False
        if math:
            if i in changed:
                notes['unmarked'].append(f'{rel}:{i + 1} math block')
            if stripped.endswith('$$'):
                math = False
            i += 1
            continue
        if stripped.startswith('$$'):
            if i in changed:
                notes['unmarked'].append(f'{rel}:{i + 1} math block')
            math = not (len(stripped) > 2 and stripped.endswith('$$'))
            i += 1
            continue
        if not stripped or stripped.startswith('{/*') or re.match(r'^(import|export)\s', stripped) or re.fullmatch(r'[-*_]{3,}', stripped):
            if i in changed and stripped and not re.fullmatch(r'[-*_]{3,}', stripped):
                notes['unmarked'].append(f'{rel}:{i + 1} {stripped[:60]}')
            i += 1
            continue

        # Table rows: mark changed cells.
        if stripped.startswith('|'):
            if i in changed:
                split = table_cells(line)
                if split and not re.fullmatch(r'\|?[\s:|-]+\|?', stripped):
                    prefix, cells, suffix = split
                    others = []
                    for pairs in pair_sets:
                        other = pairs.get(i)
                        other_split = table_cells(other) if other is not None else None
                        others.append([c.strip() for c in other_split[1]] if other_split and len(other_split[1]) == len(cells) else None)
                    new_cells, hits = [], 0
                    for k, cell in enumerate(cells):
                        same_somewhere = any(o is not None and o[k] == norm(cell).strip() for o in others)
                        if cell.strip() and not same_somewhere:
                            new_cells.append(wrap(cell))
                            hits += 1
                        else:
                            new_cells.append(cell)
                    if hits:
                        out[i] = prefix + '|'.join(new_cells) + suffix
                        notes['table'] += 1
            i += 1
            continue

        # Lines of HTML or JSX: mark the text that changed.
        if stripped.startswith('<'):
            if i in changed:
                segments = html_segments(line)
                content = content_segments(segments)
                other_contents = []
                for pairs in pair_sets:
                    other = pairs.get(i)
                    if other is None:
                        other_contents.append(None)
                        continue
                    other_segments = html_segments(other)
                    other_content = content_segments(other_segments)
                    other_contents.append([other_segments[k][1].strip() for k in other_content] if len(other_content) == len(content) else None)
                hits = 0
                for pos, k in enumerate(content):
                    text = segments[k][1]
                    if any(o is not None and o[pos] == norm(text).strip() for o in other_contents):
                        continue
                    segments[k] = (segments[k][0], wrap(text))
                    hits += 1
                if hits:
                    out[i] = ''.join(text for _, text in segments)
                    notes['html'] += 1
                elif not content and any(pairs.get(i) is not None for pairs in pair_sets) and re.search(r'\s\w+=', stripped):
                    notes['unmarked'].append(f'{rel}:{i + 1} tag attributes: {stripped[:70]}')
            i += 1
            continue

        # Headings, list items, quotes and paragraphs, with their continuation lines.
        heading = HEADING_RE.match(line)
        listed = LIST_RE.match(line)
        quoted = QUOTE_RE.match(line)
        start = i
        j = i + 1
        if not heading:
            while j < n:
                nxt = lines[j]
                ns = nxt.strip()
                if (not ns or FENCE_RE.match(nxt) or HEADING_RE.match(nxt) or LIST_RE.match(nxt)
                        or ns.startswith(('|', '<', '$$', '{/*')) or (QUOTE_RE.match(nxt) and not quoted)):
                    break
                j += 1
        unit = range(start, j)
        if any(k in changed for k in unit):
            match = heading or listed or quoted
            prefix = match.group(1) if match else line[:len(line) - len(line.lstrip())]
            first = lines[start][len(prefix):]
            last_idx = j - 1
            if last_idx == start:
                out[start] = prefix + wrap(first)
            else:
                out[start] = prefix + OPEN + first.lstrip()
                body = lines[last_idx].rstrip()
                out[last_idx] = body + CLOSE + lines[last_idx][len(body):]
            key = 'heading' if heading else 'list' if listed else 'prose'
            notes[key] += 1
        i = j

    for open_idx in reversed(title_marks):
        indent = lines[open_idx][:len(lines[open_idx]) - len(lines[open_idx].lstrip())]
        out[open_idx:open_idx] = ['', indent + CODETITLE, '']
    if meta_fields:
        notes['meta'] += 1
    return out, meta_fields, front_end


def frontmatter_end(lines):
    """Index of the line that closes the frontmatter, or -1 when there is none."""
    if lines and lines[0].strip() == '---':
        for j in range(1, len(lines)):
            if lines[j].strip() == '---':
                return j
    return -1


def meta_line(fields):
    return f'<span className="updiff-meta" data-fields="{" ".join(fields)}" />'


def insert_after_frontmatter(lines, front_end, extra):
    at = front_end + 1 if front_end >= 0 else 0
    return lines[:at] + extra + [''] + lines[at:]


# ---------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base-ref', help='upstream commit this checkout was compared against (default: upstream_commit in public/tino-changes/upstream-diff.json)')
    parser.add_argument('--upstream-ref', default='upstream/main')
    parser.add_argument('--strip', action='store_true', help='remove every highlight and the CSS block')
    parser.add_argument('--report', action='store_true', help='print what would change and write nothing')
    parser.add_argument('--locales', default='all', help='"all", "none" (English only), or a comma list such as zh,ja')
    parser.add_argument('--verbose', action='store_true', help='list every page and every unmarked change')
    args = parser.parse_args()

    files = sorted({
        p for p in git('ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', 'docs').decode('utf-8').split('\0')
        if p.endswith('.mdx') and p.startswith(SCOPES) and (ROOT / p).is_file()
    })
    if args.locales != 'all':
        wanted = set() if args.locales == 'none' else set(args.locales.split(','))
        files = [p for p in files if p.startswith('docs/en/') or p.split('/')[2] in wanted]
    files = [p for p in files if not p.startswith(EXCLUDED_PREFIXES)]

    style_text = STYLE.read_text(encoding='utf-8')
    style_clean = re.sub(r'\n*' + re.escape(CSS_START) + r'.*?' + re.escape(CSS_END) + r'\n?', '\n', style_text, flags=re.S)
    if style_clean != style_text:
        style_clean = style_clean.rstrip('\n') + '\n'

    if args.strip:
        written = 0
        for rel in files:
            raw = (ROOT / rel).read_bytes().decode('utf-8')
            crlf = '\r\n' in raw
            text = raw.replace('\r\n', '\n')
            clean = strip(text)
            if clean != text:
                written += 1
                if not args.report:
                    (ROOT / rel).write_bytes((clean.replace('\n', '\r\n') if crlf else clean).encode('utf-8'))
        if style_clean != style_text and not args.report:
            STYLE.write_text(style_clean, encoding='utf-8', newline='\n')
        print(f'stripped highlights from {written} pages' + (' (report only)' if args.report else ''))
        return

    base_ref = args.base_ref or json.loads((ROOT / 'public/tino-changes/upstream-diff.json').read_text(encoding='utf-8'))['upstream_commit']
    refs = [git('rev-parse', base_ref).decode().strip(), git('rev-parse', args.upstream_ref).decode().strip()]
    trees = [tree(ref) for ref in refs]
    content = blobs([sha for t in trees for sha in t.values()])

    totals = {k: 0 for k in ('prose', 'list', 'heading', 'table', 'html', 'code', 'codetitle', 'meta')}
    pages, new_pages, unmarked, removed_total, failures = [], [], [], 0, []
    for rel in files:
        upstream_path = rel.removeprefix('docs/en/').removeprefix('docs/i18n/')
        raw = (ROOT / rel).read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        if crlf and raw.count('\r\n') != raw.count('\n'):
            failures.append(rel + ' (mixed line endings)')
            continue
        text = raw.replace('\r\n', '\n')
        clean = strip(text)
        lines = clean.split('\n')
        fork_norm = [norm(line) for line in lines]
        notes = {k: 0 for k in totals}
        notes['unmarked'] = []

        uppers = [content[t[upstream_path]].replace('\r\n', '\n').split('\n') if upstream_path in t else None for t in trees]
        if all(u is None for u in uppers):
            front_end = frontmatter_end(lines)
            fields = [k for k in ('title', 'description') if any(l.startswith(k + ':') for l in lines[1:max(front_end, 1)])]
            marked = insert_after_frontmatter(lines, front_end, ([meta_line(fields)] if fields else []) + [PAGE_LINE])
            new_pages.append(rel)
        else:
            changed, pair_sets, removed = None, [], None
            for upper in uppers:
                up_norm = [norm(line) for line in upper] if upper is not None else None
                c, pairs, gone = alignment(fork_norm, up_norm)
                changed = c if changed is None else changed & c
                pair_sets.append(pairs)
                removed = gone if removed is None else removed
            changed = {k for k in changed if lines[k].strip()}
            tip_lines = set(norm(line) for line in uppers[1]) if uppers[1] is not None else set()
            removed = [line for line in removed if line.strip() and line in tip_lines]
            removed_total += len(removed)
            if not changed:
                marked = lines
            else:
                marked, fields, front_end = mark_page(lines, changed, pair_sets, notes, rel)
                if fields:
                    marked = insert_after_frontmatter(marked, front_end, [meta_line(fields)])
            if changed or removed:
                pages.append((rel, len(changed), len(removed)))
        unmarked.extend(notes.pop('unmarked'))
        for k in totals:
            totals[k] += notes[k]

        result = '\n'.join(marked)
        if strip(result) != clean:
            failures.append(rel)
            continue
        if result != text and not args.report:
            (ROOT / rel).write_bytes((result.replace('\n', '\r\n') if crlf else result).encode('utf-8'))

    if not args.report:
        STYLE.write_text(style_clean.rstrip('\n') + '\n\n' + CSS + '\n', encoding='utf-8', newline='\n')

    print(f'base {refs[0][:8]}, upstream {refs[1][:8]}; {len(files)} pages read')
    print(f'pages with highlighted changes: {sum(1 for p in pages if p[1])}; new pages: {len(new_pages)}')
    print('marked units: ' + ', '.join(f'{k} {v}' for k, v in totals.items()))
    print(f'removed upstream lines (not visible): {removed_total}')
    print(f'changes that could not be marked: {len(unmarked)}')
    if args.verbose:
        for rel, n_changed, n_removed in pages:
            print(f'  {n_changed:4d} changed {n_removed:4d} removed  {rel}')
        for rel in new_pages:
            print(f'  new page  {rel}')
    for item in unmarked if args.verbose else unmarked[:20]:
        print(f'  unmarked: {item}')
    if failures:
        print('NOT WRITTEN, markup did not strip back to the original:', *failures, sep='\n  ')
        sys.exit(1)


if __name__ == '__main__':
    main()

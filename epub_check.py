#!/usr/bin/env python3
"""Read-only EPUB proofing checks. Python 3.10+, standard library only."""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import re
import sys
from urllib.parse import unquote, urlsplit
import posixpath as pp
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_STORED

VERSION = '0.2.0'
EPUB = '{http://www.idpf.org/2007/ops}'
CONTAINER = 'META-INF/container.xml'
MAX_XML = 16 * 1024 * 1024
MAX_TOTAL = 128 * 1024 * 1024
CJK = r'[\u3400-\u9fff]'
CJK_GAP = re.compile(CJK + r'[ \t]{2,}(?=' + CJK + ')')
UNSAFE_XML = re.compile(rb'<!ENTITY|<!DOCTYPE[^>]*(?:SYSTEM|PUBLIC|\[)', re.I)
OCR_BAD = re.compile('[\ufffd\ufffc]')
TEXT_TAGS = {'p', 'li', 'blockquote', 'figcaption', 'td', 'th', 'dd', 'dt',
             'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}

@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    file: str
    detail: str

def local(name):
    return name.rsplit('}', 1)[-1]

def resolve(base, href):
    """Resolve root-relative or chapter-relative paths without leaving the ZIP."""
    value = urlsplit(href)
    if value.scheme or value.netloc:
        return None
    path = unquote(value.path)
    if not path:
        return base, unquote(value.fragment)
    p = pp.normpath(path.lstrip('/') if path.startswith('/') else pp.join(pp.dirname(base), path))
    if p in {'', '.', '..'} or p.startswith('../') or '\\' in p:
        raise ValueError('reference does not resolve inside the EPUB')
    return p, unquote(value.fragment)

def scan(archive, structure=None):
    out = []
    if structure is None:
        structure = {'spines': {}, 'toc': {}, 'note_links': set()}
    def note(level, code, file, detail):
        out.append(Finding(level, code, file, detail))

    infos = archive.infolist()
    names = set(archive.namelist())
    for name, count in Counter(i.filename for i in infos).items():
        if count > 1:
            note('error', 'ZIP_DUPLICATE', name, f'{count} archive entries share this name')
    if (not infos or infos[0].filename != 'mimetype' or
            infos[0].compress_type != ZIP_STORED or infos[0].file_size != 20 or
            archive.read(infos[0]) != b'application/epub+zip'):
        note('error', 'MIMETYPE', 'mimetype', 'expected the first entry to be uncompressed and exactly application/epub+zip')

    budget = MAX_TOTAL
    docs = {}
    def xml(name):
        nonlocal budget
        if name in docs:
            return docs[name]
        docs[name] = None
        if name not in names:
            note('error', 'MISSING_XML', name, 'file not in archive')
            return None
        size = archive.getinfo(name).file_size
        if size > min(MAX_XML, budget):
            note('error', 'XML_SIZE', name, 'document exceeds the XML reading budget')
            return None
        budget -= size
        try:
            data = archive.read(name)
            if UNSAFE_XML.search(data.replace(b'\x00', b'')):
                note('error', 'UNSUPPORTED_XML_DECLARATION', name, 'external DTD or entity declarations are not read')
                return None
            docs[name] = ET.fromstring(data)
        except (ET.ParseError, RuntimeError, BadZipFile, NotImplementedError, LookupError, ValueError, OSError) as exc:
            note('error', 'UNREADABLE_XML', name, str(exc))
        return docs[name]

    root = xml(CONTAINER)
    if root is None:
        return out
    packages = list(dict.fromkeys(node.get('full-path') for node in root.iter()
                  if local(node.tag) == 'rootfile' and node.get('full-path')))
    if not packages:
        note('error', 'NO_PACKAGE', CONTAINER, 'no rootfile full-path')
        return out
    book_docs = {}
    for package in packages:
        opf = xml(package)
        if opf is None:
            continue
        manifest, nav = {}, []
        for node in opf.iter():
            if local(node.tag) != 'item':
                continue
            item_id, href = node.get('id'), node.get('href')
            if not item_id or not href:
                note('error', 'MANIFEST_ITEM', package, 'manifest item without id or href')
                continue
            if item_id in manifest:
                note('error', 'MANIFEST_DUPLICATE_ID', package, item_id)
            try:
                resolved = resolve(package, href)
            except ValueError as exc:
                note('error', 'INVALID_REFERENCE', package, f'{href!r}: {exc}')
                continue
            media = node.get('media-type', '')
            manifest[item_id] = resolved, media
            if not resolved:
                continue
            target = resolved[0]
            if target not in names:
                note('error', 'MANIFEST_MISSING_FILE', package, target)
            elif media in {'application/xhtml+xml', 'application/x-dtbncx+xml'}:
                book_docs[target] = media
            if 'nav' in node.get('properties', '').split():
                nav.append(target)
        spine = [x.get('idref') for x in opf.iter() if local(x.tag) == 'itemref']
        if not spine:
            note('error', 'EMPTY_SPINE', package, 'no reading order found')
        structure['spines'][package] = [
            manifest[ref][0][0] for ref in spine if ref in manifest and manifest[ref][0]
        ]
        for ref in spine:
            if ref not in manifest:
                note('error', 'SPINE_MISSING_ID', package, repr(ref))
        if (opf.get('version') or '').startswith('3') and len(nav) != 1:
            note('error', 'NAV_COUNT', package, f'expected one EPUB 3 navigation document, found {len(nav)}')
        for path in nav:
            doc = xml(path)
            if doc is None:
                continue
            sections = [n for n in doc.iter() if local(n.tag) == 'nav'
                        and 'toc' in n.get(EPUB+'type', '').split()]
            if not sections:
                note('error', 'NAV_NO_TOC', path, 'navigation document has no epub:type="toc" nav')
            targets = []
            for section in sections:
                for anchor in section.iter():
                    if local(anchor.tag) != 'a' or not anchor.get('href'):
                        continue
                    try:
                        target = resolve(path,anchor.get('href'))
                    except ValueError:
                        continue  # The ordinary link scan reports it.
                    if target is not None:
                        targets.append(target[0] + ('#' + target[1] if target[1] else ''))
            structure['toc'][path] = targets

    id_index, references, footnotes = {}, [], []
    for path, media in book_docs.items():
        doc = xml(path)
        if doc is None:
            continue
        ids = set()
        id_index[path] = ids
        for i, node in enumerate(doc.iter(), 1):
            tag = local(node.tag)
            anchor_id = node.get('id') or node.get('{http://www.w3.org/XML/1998/namespace}id')
            if anchor_id:
                if anchor_id in ids:
                    note('error', 'DUPLICATE_ANCHOR', path, anchor_id)
                ids.add(anchor_id)
            attr = 'src' if tag in {'content', 'img', 'audio', 'video', 'source'} else 'href'
            href = node.get(attr) or node.get('{http://www.w3.org/1999/xlink}'+attr)
            if href and tag in {'a', 'content', 'img', 'image', 'audio', 'video', 'source', 'link'}:
                references.append((path, href))
            if 'noteref' in node.get(EPUB+'type','').split():
                if href:
                    footnotes.append((path, anchor_id, href))
                else:
                    note('error', 'NOTE_NO_HREF', path, f'noteref without href at element {i}')
            if media != 'application/xhtml+xml' or tag not in TEXT_TAGS:
                continue
            value = ''.join(node.itertext())
            label = f'<{tag}> #{anchor_id}' if anchor_id else f'<{tag}> element {i}'
            for code, pattern in [('OCR_REPLACEMENT', OCR_BAD), ('CJK_WIDE_SPACE', CJK_GAP)]:
                for match in pattern.finditer(value):
                    context = value[max(0,match.start()-12):match.end()+12]
                    note('review', code, path, f'{label}: {context!r}')

    for path, href in references:
        try:
            target = resolve(path, href)
        except ValueError as exc:
            note('error','INVALID_REFERENCE',path,f'{href!r}: {exc}')
            continue
        if not target:
            continue
        dest, anchor = target
        if dest not in names:
            note('error','LINK_MISSING_FILE',path,href)
        elif anchor and dest in id_index and anchor not in id_index[dest]:
            note('error','LINK_MISSING_ANCHOR',path,href)

    for path, source_id, href in footnotes:
        if not source_id:
            note('review','NOTE_REF_NO_ID',path,href)
            continue
        try:
            target = resolve(path,href)
        except ValueError:
            continue
        if not target or not target[1] or target[1] not in id_index.get(target[0], set()):
            continue
        doc = docs[target[0]]
        anchor = next((n for n in doc.iter() if
                       (n.get('id') or n.get('{http://www.w3.org/XML/1998/namespace}id'))==target[1]),None)
        candidates = [anchor] if anchor is not None else []
        if anchor is not None:
            parents = {c:p for p in doc.iter() for c in p}
            for ancestor in [parents.get(anchor), parents.get(parents.get(anchor))]:
                if ancestor is not None and (local(ancestor.tag) in {'aside','li','p'} or
                      set(ancestor.get(EPUB+'type','').split()) & {'footnote','endnote','rearnote'}):
                    candidates.append(ancestor)
        found = False
        for part in candidates:
            for node in part.iter():
                if local(node.tag) != 'a' or not node.get('href'):
                    continue
                try:
                    if resolve(target[0], node.get('href')) == (path,source_id):
                        found = True
                except ValueError:
                    continue
        structure['note_links'].add((path, source_id, target[0], target[1], found))
        if not found:
            note('review','NOTE_BACKLINK',path,f'#{source_id} → {href}')
    return list(dict.fromkeys(out))

def inspect_file(path):
    structure = {'spines': {}, 'toc': {}, 'note_links': set()}
    try:
        with ZipFile(path) as handle:
            findings = scan(handle, structure)
    except (OSError, RuntimeError, BadZipFile, NotImplementedError) as exc:
        return [Finding('error','UNREADABLE_EPUB',path,str(exc))],structure,True
    return findings,structure,False

def compare(before, after, old, new):
    previous, current = set(before), set(after)
    result = {
        'added_findings': [asdict(f) for f in after if f not in previous],
        'resolved_findings': [asdict(f) for f in before if f not in current],
    }
    for key in ('spines','toc'):
        records = []
        for container in sorted(old[key].keys() | new[key].keys()):
            a = old[key].get(container,[])
            b = new[key].get(container,[])
            if a == b:
                continue
            # Distinguish insertions/deletions from changes to relative order.
            ca,cb = Counter(a),Counter(b)
            shared = ca & cb
            def surviving(seq):
                left = shared.copy()
                answer = []
                for item in seq:
                    if left[item]:
                        answer.append(item)
                        left[item] -= 1
                return answer
            records.append({'file':container,'added':list((cb-ca).elements()),
                            'removed':list((ca-cb).elements()),
                            'reordered':surviving(a)!=surviving(b)})
        result[key] = records
    # Use structured records to avoid flattening # and arrows in JSON paths.
    def note_links(items):
        return [dict(zip(('from_file','from_id','to_file','to_id','has_backlink'),row))
                for row in sorted(items)]
    result['added_note_links'] = note_links(new['note_links']-old['note_links'])
    result['removed_note_links'] = note_links(old['note_links']-new['note_links'])
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('epub',help='EPUB file to inspect, never modified')
    parser.add_argument('--baseline',help='compare with a previous EPUB; neither file is modified')
    parser.add_argument('--json',action='store_true',help='emit JSON instead of text')
    parser.add_argument('--strict',action='store_true',help='also fail on review flags')
    parser.add_argument('--version',action='version',version=VERSION)
    args = parser.parse_args()
    out, structure, unavailable = inspect_file(args.epub)
    delta = None
    baseline_note = None
    if args.baseline:
        before, old, unreadable = inspect_file(args.baseline)
        if unreadable or unavailable:
            baseline_note = 'comparison unavailable: one of the files cannot be opened'
        elif any(f.code in {'NO_PACKAGE','MISSING_XML','UNREADABLE_XML','XML_SIZE',
                             'UNSUPPORTED_XML_DECLARATION','ZIP_DUPLICATE',
                             'MANIFEST_MISSING_FILE'}
                 for f in before + out):
            baseline_note = 'comparison withheld: package or content is incomplete or ambiguous'
            unavailable = True
        else:
            delta = compare(before, out, old, structure)
        unavailable |= unreadable
    counts = Counter(f.level for f in out)
    if args.json:
        report = {'version':VERSION,'epub':args.epub,'errors':counts['error'],
                  'review':counts['review'],'findings':[asdict(f) for f in out]}
        if args.baseline:
            report.update(baseline=args.baseline,comparison=delta,comparison_note=baseline_note)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for f in out:
            print(f'{f.level}: {f.code} | {f.file} | {f.detail}')
        if delta is not None:
            for key, values in delta.items():
                print(f'{key}: {len(values)}')
                for item in values:
                    print('  '+json.dumps(item,ensure_ascii=False))
        if baseline_note:
            print(baseline_note, file=sys.stderr)
        print(f"{counts['error']} structural error(s), {counts['review']} review flag(s).")
    return 2 if unavailable else int(bool(counts['error'] or (args.strict and counts['review'])))

if __name__ == '__main__':
    sys.exit(main())

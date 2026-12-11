"""Merge a local bawiki-data snapshot into the Core student catalog."""
import argparse
import ast
import csv
import io
import json
from pathlib import Path
import re
import sys
import unicodedata
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.student_catalog import normalize_name


def split_outfit(value):
    return re.fullmatch(r'(.+)\(([^()]*)\)', unicodedata.normalize('NFKC', value).strip())


def outfit_groups(students, suffixes):
    """Join equivalent costume labels from the source and each record's named forms."""
    groups = []
    rows = [[key, *values] for key, values in suffixes.items()]
    rows += [['魔法', '魔法少女', 'マジカル', 'magical'], ['赛车', 'レーシング', 'racing']]
    for student in students.values():
        rows.append([match[2] for field in ('name', 'jp_name', 'en_name')
                     if (match := split_outfit(student.get(field, '')))])
    for values in rows:
        merged = {normalize_name(value): value for value in values}
        if not merged:
            continue
        remaining = []
        for group in groups:
            if merged.keys() & group.keys():
                merged.update(group)
            else:
                remaining.append(group)
        groups = [*remaining, merged]
    return {key: tuple(sorted(group.values(), key=normalize_name))
            for group in groups for key in group}


def outfit_aliases(row, groups):
    """Mirror known prefix aliases without borrowing names from another student."""
    fields = [row.get(key, '') for key in ('name', 'jp_name', 'en_name')]
    variants = next((groups[normalize_name(match[2])] for field in fields
                     if (match := split_outfit(field)) and normalize_name(match[2]) in groups), ())
    if not variants:
        return []
    labels = {normalize_name(value) for value in variants}
    prefixes = sorted(variants, key=len, reverse=True)
    bases = set()
    for value in [*fields, *row['aliases']]:
        match = split_outfit(value)
        if match:
            if normalize_name(match[2]) in labels:
                bases.add(match[1].strip())
        else:
            text = unicodedata.normalize('NFKC', value).strip()
            for prefix in prefixes:
                if text.casefold().startswith(prefix.casefold()):
                    base = text[len(prefix):].strip()
                    if base and '(' not in base and ')' not in base:
                        bases.add(base)
                    break
    return [alias for base in sorted(bases) for label in variants
            for alias in (f'{label}{base}', f'{base}（{label}）')]


def build(source, previous, portrait_rows, legacy_rows):
    names = json.loads((source / 'student_id_map.json').read_text(encoding='utf-8'))
    aliases = json.loads((source / 'stu_alias.json').read_text(encoding='utf-8'))
    suffixes = json.loads((source / 'suffix_alias.json').read_text(encoding='utf-8'))
    by_name = {}
    for name, values in aliases.items():
        by_name.setdefault(normalize_name(name), []).append((name, values))
    students = {key: dict(row, aliases=list(row.get('aliases', [])))
                for key, row in previous.items()}

    def add_aliases(student_id, values):
        row = students[student_id]
        known = {normalize_name(value) for value in (
            row['name'], row.get('jp_name', ''), row.get('en_name', ''),
            row.get('dev_name', ''), *row['aliases']) if value}
        for value in values:
            if value and normalize_name(value) not in known:
                row['aliases'].append(value)
                known.add(normalize_name(value))

    for student_id, record in names.items():
        matches = by_name.get(normalize_name(record['name']), [])
        if len(matches) != 1:
            raise ValueError(f'Expected one alias record for {student_id}: {record["name"]}')
        name, values = matches[0]
        row = students.setdefault(student_id, {'name': record['name'], 'aliases': []})
        # Existing display names are locally maintained; upstream names remain aliases.
        add_aliases(student_id, [record['name'], name, *values])

    for row in [*legacy_rows, *portrait_rows]:
        student_id = row['id']
        if student_id not in students:
            raise ValueError(f'Portrait student missing from ID source: {student_id}')
        target = students[student_id]
        fields = ('cn_name', 'jp_name', 'en_name', 'dev_name')
        add_aliases(student_id, [row.get(key) for key in fields])
        for key in ('jp_name', 'en_name', 'dev_name'):
            if row.get(key) and not target.get(key):
                target[key] = row[key]

    # Import the upstream names as compatibility aliases, without changing its config.
    tree = ast.parse((ROOT / 'core/config/default_config.py').read_text(encoding='utf-8'))
    static = json.loads(next(ast.literal_eval(node.value) for node in tree.body
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
        and target.id == 'STATIC_DEFAULT_CONFIG' for target in node.targets)))
    japanese = {}
    for student_id, row in students.items():
        if row.get('jp_name'):
            japanese.setdefault(normalize_name(row['jp_name']), []).append(student_id)
    for row in static['student_names']:
        for student_id in japanese.get(normalize_name(row['JP_name']), []):
            add_aliases(student_id, [row.get(key) for key in ('CN_name', 'JP_name', 'Global_name')])
            if not students[student_id].get('en_name'):
                students[student_id]['en_name'] = row.get('Global_name', '')
    # Preserve the name still used by the upstream hard-stage drop table.
    add_aliases('10015', ['爱丽丝宝贝'])
    groups = outfit_groups(students, suffixes)
    owners = {}
    for student_id, row in students.items():
        for value in [student_id, row['name'], row.get('jp_name'), row.get('en_name'),
                      row.get('dev_name'), *row['aliases']]:
            if value:
                owners.setdefault(normalize_name(value), set()).add(student_id)
    for student_id, row in students.items():
        # Generated spellings must not take an existing name away from its owner.
        add_aliases(student_id, [value for value in outfit_aliases(row, groups)
                                if normalize_name(value) not in owners
                                or student_id in owners[normalize_name(value)]])
    for student_id, row in students.items():
        values = row['aliases']
        row['aliases'] = []
        add_aliases(student_id, values)
    return {key: students[key] for key in sorted(students, key=int)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True,
                        help='Local data directory with the three bawiki JSON files')
    parser.add_argument('--revision', required=True, help='Source Git commit for provenance')
    parser.add_argument('--lesson-cards', type=Path, help='Native card ZIP with mapping.csv')
    parser.add_argument('--legacy-mapping', type=Path, help='One-time import of the old lesson CSV')
    parser.add_argument('--output', type=Path, default=ROOT / 'core/data/students.json')
    args = parser.parse_args()
    previous = json.loads(args.output.read_text(encoding='utf-8'))['students'] if args.output.exists() else {}
    portrait_rows, legacy_rows = [], []
    if args.lesson_cards:
        with zipfile.ZipFile(args.lesson_cards) as archive:
            portrait_rows = list(csv.DictReader(io.StringIO(archive.read('mapping.csv').decode('utf-8-sig'))))
    if args.legacy_mapping:
        with args.legacy_mapping.open(encoding='utf-8-sig', newline='') as stream:
            legacy_rows = list(csv.DictReader(stream))
    students = build(args.source, previous, portrait_rows, legacy_rows)
    catalog = {'source': {'repository': 'https://github.com/DD1605/bawiki-data',
                          'revision': args.revision}, 'students': students}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared {len(students)} students: {args.output}')


if __name__ == '__main__':
    main()

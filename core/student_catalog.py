"""Shared student names and aliases, independent of portrait assets and game locale."""
from functools import lru_cache
import json
import logging
from pathlib import Path
import unicodedata


CATALOG_PATH = Path(__file__).resolve().parent / "data/students.json"


def normalize_name(value):
    return ''.join(char for char in unicodedata.normalize('NFKC', str(value)).casefold()
                   if char.isalnum())


@lru_cache(maxsize=1)
def load_catalog():
    try:
        students = json.loads(CATALOG_PATH.read_text(encoding='utf-8'))['students']
        if not isinstance(students, dict):
            raise ValueError('Expected student records indexed by ID')
        return students
    except (OSError, ValueError, KeyError, TypeError) as error:
        logging.getLogger(__name__).warning('Student catalog unavailable: %s', error)
        return {}


@lru_cache(maxsize=1)
def name_index():
    """Keep all candidates for ambiguous aliases; callers must not pick the first."""
    index = {}
    for student_id, row in load_catalog().items():
        values = [student_id, row['name'], row.get('jp_name'), row.get('en_name'),
                  row.get('dev_name'), *row.get('aliases', [])]
        for value in values:
            if value:
                key = normalize_name(value)
                if key:
                    index.setdefault(key, set()).add(student_id)
    return {name: tuple(sorted(ids, key=int)) for name, ids in index.items()}


def find_student_ids(name):
    return name_index().get(normalize_name(name), ())


def resolve_student(name):
    """Resolve an ID or an unambiguous name, without requiring a portrait template."""
    student_id = str(name).strip()
    if student_id in load_catalog():
        return student_id
    candidates = find_student_ids(name)
    return candidates[0] if len(candidates) == 1 else None


def display_name(student_id):
    student_id = str(student_id)
    return load_catalog().get(student_id, {}).get('name') or student_id

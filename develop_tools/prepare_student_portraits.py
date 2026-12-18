"""Prepare compact collection portraits for Core-backed student pickers."""
import argparse
import io
import json
from pathlib import Path
import zipfile

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection_zip', type=Path)
    parser.add_argument('--width', type=int, default=96)
    args = parser.parse_args()
    catalog_path = ROOT / 'core/data/students.json'
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    output = ROOT / 'src/images/student_portraits'
    output.mkdir(parents=True, exist_ok=True)
    prepared = []
    with zipfile.ZipFile(args.collection_zip) as archive:
        mapping = next(name for name in archive.namelist() if name.endswith('/mapping.json'))
        prefix = mapping.removesuffix('mapping.json')
        for row in json.loads(archive.read(mapping)):
            student_id = str(row['id'])
            student = catalog['students'][student_id]
            with Image.open(io.BytesIO(archive.read(prefix + row['filename']))) as original:
                image = original.convert('RGB')
                height = round(image.height * args.width / image.width)
                image = image.resize((args.width, height), Image.Resampling.LANCZOS)
                path = output / f'{student_id}.webp'
                image.save(path, quality=90, method=4)
            student['portrait'] = path.relative_to(ROOT).as_posix()
            student['bullet_type'] = row['bullet_type']
            prepared.append(student_id)
    for student_id in prepared:
        (output / f'{student_id}.png').unlink(missing_ok=True)
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Prepared {len(prepared)} portraits: {sum((output / (key + ".webp")).stat().st_size for key in prepared)} bytes')


if __name__ == '__main__':
    main()

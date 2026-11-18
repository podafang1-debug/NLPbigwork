"""Restore and verify the offline supplement distributed in ZIP parts."""

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def matches(path, spec):
    return path.is_file() and path.stat().st_size == spec['bytes'] and sha256(path) == spec['sha256']


def inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f'Path outside package: {relative}')
    return path


def restore(package, output):
    package = package.resolve()
    output = output.resolve()
    manifest = json.loads((package / 'manifest.json').read_text(encoding='utf-8'))
    archives = {}
    for name, spec in manifest['archives'].items():
        path = inside(package, name)
        if not matches(path, spec):
            raise ValueError(f'Missing or damaged archive: {path}')
        archives[name] = path

    targets = [(inside(output, name), spec) for name, spec in manifest['files'].items()]
    for target, spec in targets:
        if target.exists() and not matches(target, spec):
            raise ValueError(f'Existing file differs: {target}. Use --output to choose another folder.')

    for target, spec in targets:
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            staged = Path(temp) / target.name
            with staged.open('wb') as combined:
                for part in spec['parts']:
                    with ZipFile(archives[part['archive']]) as archive, archive.open(part['member']) as member:
                        shutil.copyfileobj(member, combined, length=1024 * 1024)
            if not matches(staged, spec):
                raise ValueError(f'Restored file failed checksum: {target}')
            staged.replace(target)
    return len(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        count = restore(ROOT / '数据包', args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(f'Verified {count} files in {args.output.resolve()}')


if __name__ == '__main__':
    main()

"""Restore the frozen release from the checked archive without a model/API call."""
import hashlib
import zipfile
from pathlib import Path

def main():
    root=Path(__file__).resolve().parent
    archive=root/'NLP交付包_v1_20261105.zip';output=(root/'交付包').resolve()
    assert hashlib.sha256(archive.read_bytes()).hexdigest()=='d872da4f1f9818a3fad200e3f31cc205f63aa968726d5dcc2b593e730e702117','Archive checksum mismatch'
    count=0
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            if entry.is_dir():continue
            parts=Path(entry.filename).parts
            assert parts[0]=='NLP交付包' and '..' not in parts,'Unexpected archive path'
            target=(output/Path(*parts[1:])).resolve()
            assert target.is_relative_to(output),'Archive path outside release directory'
            target.parent.mkdir(parents=True,exist_ok=True)
            content=z.read(entry)
            if not target.exists() or target.read_bytes()!=content:target.write_bytes(content)
            count+=1
    print(f'Restored {count} release files. No API calls were made.')
if __name__=='__main__':main()

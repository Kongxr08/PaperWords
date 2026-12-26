"""Extract only the release's offline data. Never launch the packaged executable."""
import argparse
import hashlib
from pathlib import Path
import tempfile
import zipfile
from PyInstaller.archive.readers import CArchiveReader

RELEASE = '647c4e67f0b1fa5cf185f00e2dee9e8f9ab4ed9433b101d5a7d15f2e8bd8db80'
LEXICON = '3dbf171905aea65c22047fa28f056ccf3e19deeaf9b6b0d4908ee863e0883ee7'
target = Path(__file__).resolve().parents[1] / 'lexicon.pwd'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('archive', type=Path)
args = parser.parse_args()
if hashlib.sha256(args.archive.read_bytes()).hexdigest() != RELEASE:
    raise SystemExit('Expected the original PaperWords v1.0.0 Windows ZIP.')
with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(args.archive) as bundle:
    exe = Path(folder) / 'PaperWords.exe'
    exe.write_bytes(bundle.read('PaperWords.exe'))
    data = CArchiveReader(str(exe)).extract('lexicon.pwd')
if hashlib.sha256(data).hexdigest() != LEXICON:
    raise SystemExit('Unexpected dictionary checksum.')
if target.exists() and target.read_bytes() != data:
    raise SystemExit('Refusing to overwrite an existing dictionary.')
if not target.exists():
    target.write_bytes(data)
print('Verified lexicon.pwd')

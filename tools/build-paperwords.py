"""Build with the dedicated 64-bit Windows Python 3.12 + PyInstaller environment."""
import os
from pathlib import Path
import subprocess
import sys
import shutil
import zipfile
import importlib.metadata

WORK = Path(__file__).resolve().parent
OUT = WORK.parent / 'dist'
OUT.mkdir(exist_ok=True)
APP = WORK.parent
if not (APP/'lexicon.pwd').is_file():
    raise SystemExit('Run tools/extract_lexicon.py first. See README.md.')
BUILD = WORK / 'pw-build'
ASSETS = ['SmartSelect.exe', 'Speak.exe', 'lexicon.pwd', 'Sources.txt', 'index.html', 'style.css', 'PaperWords.ico', 'PaperWords-48.png', 'selection.ps1']
net = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319'
metadata = Path(os.environ['SystemRoot']) / 'System32/WinMetadata'
refs = [metadata / ('Windows.' + name + '.winmd')
        for name in ('Media', 'Foundation', 'Graphics', 'Globalization', 'Storage')]
ocr = ['/define:PW_OCR', '/reference:System.Runtime.dll', '/reference:System.Runtime.WindowsRuntime.dll',
       *['/reference:'+str(path) for path in refs]] if all(p.is_file() for p in refs) else []
print('Building selection helper with local OCR:', bool(ocr), flush=True)
speech=[metadata/(name+'.winmd') for name in ('Windows.Media','Windows.Storage','Windows.Foundation','Windows.Globalization')]
tts=['/define:PW_TTS','/reference:System.Runtime.dll','/reference:System.Runtime.WindowsRuntime.dll',
     *['/reference:'+str(path) for path in speech]] if all(path.is_file() for path in speech) else []
subprocess.run([str(net/'csc.exe'), '/nologo','/target:winexe','/codepage:65001','/out:'+str(APP/'Speak.exe'),
                *tts,'/reference:Microsoft.CSharp.dll',str(APP/'Speak.cs')],check=True)
subprocess.run([str(net/'csc.exe'), '/nologo','/target:winexe','/codepage:65001','/out:'+str(APP/'SmartSelect.exe'),
                *ocr,
                *['/reference:'+str(net/'WPF'/name) for name in ('WindowsBase.dll','UIAutomationClient.dll','UIAutomationTypes.dll')],
                '/reference:System.Drawing.dll','/reference:System.Windows.Forms.dll',str(APP/'SmartSelect.cs')],check=True)
ART = ['logo', 'clip', 'arrow', 'collapse', 'out', 'sliders', 'spark']
BUILD.mkdir(exist_ok=True)
os.environ['PYINSTALLER_CONFIG_DIR'] = str(BUILD / 'config')
runtime = Path(sys.base_prefix)
licenses = BUILD / 'licenses'
licenses.mkdir(exist_ok=True)
shutil.copyfile(runtime / 'LICENSE.txt', licenses / 'Python.txt')
shutil.copyfile(runtime / 'tcl/tk8.6/license.terms', licenses / 'Tcl-Tk.txt')
pdf = importlib.metadata.distribution('pypdfium2')
docs = [p for p in pdf.files if '.dist-info/licenses/' in str(p)]
assert docs, 'Missing bundled PDFium notices'
for doc in docs:
    destination = licenses/'PDFium'/str(doc).split('.dist-info/licenses/',1)[1]
    destination.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(doc.locate(), destination)
cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onefile',
       '--noupx', '--name', 'PaperWords-Agent-0.5.1', '--icon', str(APP / 'PaperWords.ico'),
       '--distpath', str(BUILD / 'dist'), '--workpath', str(BUILD / 'obj'),
       '--specpath', str(BUILD), '--add-data', f'{licenses}:licenses']
for asset in ASSETS:
    cmd.extend(['--add-data', f'{APP / asset}:.'])
for name in ART:
    cmd.extend(['--add-data', f'{APP / "art" / (name + ".png")}:art'])
subprocess.run([*cmd, str(APP / 'desktop.py')], cwd=WORK, check=True)
exe = BUILD / 'dist/PaperWords-Agent-0.5.1.exe'
from PyInstaller.archive.readers import CArchiveReader
archive = CArchiveReader(str(exe))
assert {'server','offline','academic','terms','reader_agent','reading','library','reading_panel',
        'context_card','reader_ui','memory_panel','learning','paper_index','paper_view',
        'quick_card','reader_style','answer_style','wps_link','wps_reader','evidence','evidence_view',
        'reading_tools','appearance','pypdfium2','pypdfium2_raw','pypdfium2_cfg'}.issubset(
            archive.open_embedded_archive('PYZ.pyz').toc)
names = {name.replace('\\', '/') for name in archive.toc}
for name in ART:
    assert f'art/{name}.png' in names
for filename in ASSETS + ['python312.dll', '_tkinter.pyd', '_sqlite3.pyd', '_ssl.pyd',
                          '_tcl_data/init.tcl', '_tk_data/tk.tcl', 'licenses/Python.txt',
                          'pypdfium2_raw/pdfium.dll', 'pypdfium2_raw/version.json']:
    assert filename in names, filename
assert len([name for name in names if name.startswith('licenses/PDFium/')]) == len(docs)
assert not any(name.lower().startswith('data/') or name.lower().endswith(
    ('settings.json', '.sqlite3', 'desktop-error.txt', 'desktop-status.txt', '.lnk')) for name in names)
assert archive.extract('lexicon.pwd') == (APP / 'lexicon.pwd').read_bytes()
assert (APP/'lexicon.pwd').stat().st_size > 30_000_000
print('Verified packaged assets, libraries, and data exclusions.', flush=True)
package = OUT / 'PaperWords-Agent-0.5.1-Windows-x64.zip'
with zipfile.ZipFile(package.with_suffix('.tmp'), 'w', zipfile.ZIP_DEFLATED) as bundle:
    bundle.write(exe, exe.name)
    bundle.write(WORK / 'PaperWords-quickstart.txt', '使用说明.txt')
    bundle.write(APP / 'Sources.txt', 'licenses/Sources.txt')
    for file in licenses.rglob('*'):
        if file.is_file():
            bundle.write(file, 'licenses/' + file.relative_to(licenses).as_posix())
with zipfile.ZipFile(package.with_suffix('.tmp')) as bundle:
    assert bundle.testzip() is None
    assert bundle.read(exe.name) == exe.read_bytes()
package.with_suffix('.tmp').replace(package)
shutil.copy2(exe, OUT / exe.name)
print(package, exe.stat().st_size, flush=True)

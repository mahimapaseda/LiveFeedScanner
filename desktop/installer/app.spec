# From desktop/:  pyinstaller --noconfirm --distpath dist --workpath dist/work installer/app.spec
import re
import shutil
from importlib.metadata import distributions
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
model = root / "models" / "dinov2-small.onnx"
if not model.is_file():
    raise SystemExit("Run  python -m tools.get_models  first")

# The licence of every package that could be inside travels with the program.
notices = root / "dist" / "licences"
shutil.rmtree(notices, ignore_errors=True)
for package in distributions():
    for file in package.files or []:
        if re.search(r"licen[cs]e|copying|notice", file.name, re.I) and file.suffix not in (".py", ".pyc"):
            source = Path(package.locate_file(file))
            if source.is_file():
                target = notices / package.metadata["Name"]
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy(source, target / file.name)

a = Analysis(
    [str(root / "installer" / "start.py")],
    pathex=[str(root)],
    datas=[(str(root / "ui"), "ui"), (str(model), "models"), (str(notices), "licences"),
           (str(root / "NOTICE.txt"), "."), *collect_data_files("rapidocr")],
    hiddenimports=["uvicorn.lifespan.on", "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto"],
    excludes=["tkinter", "pytest", "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="LiveFeedDashboard", console=False, icon=str(root / "ui" / "icon.ico"))
COLLECT(exe, a.binaries, a.datas, name="LiveFeedDashboard")

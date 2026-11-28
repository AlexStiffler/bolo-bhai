import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH).parent
model = Path(os.environ["BOLOBHAI_BUILD_MODEL"])
datas = [(str(root / "assets"), "assets")]
datas += [(str(model / name), "models/whisper-base") for name in (
    "config.json", "model.bin", "tokenizer.json", "vocabulary.txt"
)]
datas += collect_data_files("faster_whisper")
for name in (
    "PySide6_Essentials", "shiboken6", "sounddevice", "numpy", "av",
    "faster-whisper", "ctranslate2", "onnxruntime", "tokenizers", "huggingface-hub",
):
    datas += copy_metadata(name)

analysis = Analysis(
    [str(root / "app" / "main.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("ctranslate2") + collect_dynamic_libs("_sounddevice_data"),
    datas=datas,
    hiddenimports=["_sounddevice_data"],
    excludes=["pytest", "ruff"],
)
pyz = PYZ(analysis.pure)
gui = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="BoloBhai", console=False,
          icon=str(root / "assets" / "BoloBhai.ico"), upx=False)
worker = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="BoloBhaiWorker",
             console=True, upx=False)
distribution = COLLECT(gui, worker, analysis.binaries, analysis.datas, name="BoloBhai", upx=False)

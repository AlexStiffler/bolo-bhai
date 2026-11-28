from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
distribution = root / "dist" / "BoloBhai"
archive = root / "dist" / "BoloBhai-Windows-x64.zip"
temporary = archive.with_suffix(".tmp")
if not (distribution / "BoloBhai.exe").is_file():
    raise SystemExit("Build BoloBhai before packaging.")
with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=3) as output:
    for path in sorted(distribution.rglob("*")):
        if path.is_file():
            output.write(path, path.relative_to(distribution.parent))
temporary.replace(archive)
print(archive)


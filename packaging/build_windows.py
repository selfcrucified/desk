"""Build only on 64-bit Windows. Stage a portable executable and verification files."""
from pathlib import Path
import hashlib
import importlib.metadata
import os
import platform
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deskapp import VERSION


def main():
    if os.name != "nt" or struct.calcsize("P") != 8 or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Use 64-bit Windows and 64-bit Python.")
    dist = ROOT / "dist"
    build = ROOT / "build"
    stage = dist / f"DESK-{VERSION}-Windows-x64"
    if stage.exists():
        shutil.rmtree(stage)
    build.mkdir(exist_ok=True)
    version_match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?", VERSION)
    if not version_match:
        raise ValueError(f"Unsupported Windows product version: {VERSION}")
    numeric = tuple(int(v or "0") for v in version_match.groups())
    version_file = build / "version_info.txt"
    version_file.write_text((ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")
                            .replace("@NUMERIC@", repr(numeric))
                            .replace("@FLAGS@", "0x2" if version_match.group(4) else "0x0")
                            .replace("@VERSION@", VERSION), encoding="utf-8")
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
            "--onefile", "--windowed", "--noupx", "--name", "DESK",
            "--distpath", str(dist), "--workpath", str(build / "pyinstaller"),
            "--specpath", str(build), "--icon", str(ROOT / "assets" / "desk.ico"),
            "--version-file", str(version_file),
            "--add-data", f"{ROOT / 'assets'}:assets", str(ROOT / "main.py")]
    subprocess.run(args, cwd=ROOT, check=True)
    stage.mkdir(parents=True)
    exe = stage / "DESK.exe"
    shutil.copy2(dist / "DESK.exe", exe)
    # Check the PE machine field rather than relying solely on the runner label.
    with exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("Invalid executable header.")
        f.seek(0x3c)
        pe_offset = struct.unpack("<I", f.read(4))[0]
        f.seek(pe_offset)
        if f.read(4) != b"PE\0\0" or struct.unpack("<H", f.read(2))[0] != 0x8664:
            raise ValueError("Expected AMD64 PE executable.")
    for name in ("RELEASE.md", "QA.md"):
        shutil.copy2(ROOT / "docs" / name, stage / name)
    licenses = stage / "licenses"
    licenses.mkdir()
    shutil.copy2(ROOT / "assets" / "OFL.txt", licenses / "Inter-OFL.txt")
    python_root = Path(sys.base_prefix)
    python_license = python_root / "LICENSE.txt"
    if not python_license.is_file():
        raise FileNotFoundError(python_license)
    shutil.copy2(python_license, licenses / "Python-LICENSE.txt")
    for library in ("tcl", "tk"):
        for license_path in (python_root / "tcl").glob(f"{library}*/license.terms"):
            shutil.copy2(license_path, licenses / f"{license_path.parent.name}-license.terms")
    pyinstaller = importlib.metadata.distribution("PyInstaller")
    for file in pyinstaller.files or ():
        if file.name.casefold().startswith(("license", "copying")):
            source = Path(pyinstaller.locate_file(file))
            if source.is_file():
                shutil.copy2(source, licenses / f"PyInstaller-{source.name}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (stage / "SHA256SUMS.txt").write_text(f"{digest}  DESK.exe\n", encoding="ascii")
    (stage / "BUILD.txt").write_text(
        f"DESK {VERSION}\nPython {sys.version.split()[0]}\nPyInstaller {pyinstaller.version}\n"
        "Windows x64, onefile, no UPX, unsigned\n", encoding="utf-8")
    print(f"{stage}\nDESK.exe: {exe.stat().st_size:,} bytes\nSHA256: {digest}")


if __name__ == "__main__":
    main()

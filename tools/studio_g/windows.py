"""Assemble a relocatable Windows runtime and test the extracted release itself."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
ASSET = "https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip"
DIGEST = "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"


def call(*cmd, **kw):
    print(">", *cmd, flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def assemble():
    work = Path(os.environ["RUNNER_TEMP"]) / "adg"
    work.mkdir(exist_ok=False)
    stage = work / "AutoDrive"
    stage.mkdir()
    target = stage / "runtime"
    call(
        "uv",
        "python",
        "install",
        "3.11.18",
        "--no-bin",
        "--no-registry",
        "--install-dir",
        work / "py",
    )
    # uv also creates a 3.11 directory junction. Resolve it before moving the tree.
    candidates = set(
        p.resolve(strict=True)
        for p in (work / "py").rglob("python.exe")
        if (p.parent / "Lib" / "os.py").exists()
    )
    if len(candidates) != 1:
        raise RuntimeError(f"Unexpected Python layout {candidates}")
    shutil.move(candidates.pop().parent, target)
    python = target / "python.exe"
    site = target / "Lib" / "site-packages"
    call(
        "uv",
        "pip",
        "install",
        "--python",
        python,
        "--target",
        site,
        "--link-mode",
        "copy",
        "--no-cache",
        "-r",
        ROOT / "tools/studio_g/windows.txt",
    )
    assets = work / "assets.zip"
    call("curl.exe", "--fail", "--location", "--retry", "4", "--output", assets, ASSET)
    if hashlib.sha256(assets.read_bytes()).hexdigest() != DIGEST:
        raise RuntimeError("MetaDrive assets hash mismatch")
    with zipfile.ZipFile(assets) as z:
        z.extractall(site / "metadrive")
    if (site / "metadrive/assets/version.txt").read_text().strip() != "0.4.3":
        raise RuntimeError("Wrong MetaDrive assets")
    shutil.copytree(
        ROOT / "studio",
        stage / "studio",
        ignore=shutil.ignore_patterns(
            "__pycache__",
            ".venv",
            "*.pyc",
            "models",
            "test_*.py",
            "*.md",
            "install_studio.*",
            "start_studio.*",
        ),
    )
    shutil.copyfile(ROOT / "LICENSE", stage / "LICENSE")
    shutil.copyfile(ROOT / "tools/studio_g/START.txt", stage / "START.txt")
    (stage / "VERSION.txt").write_text(
        "R2.3-G Preview 1\n" + os.environ["GITHUB_SHA"] + "\n"
    )
    call(
        Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe",
        "/nologo",
        "/target:exe",
        "/platform:x64",
        "/codepage:65001",
        "/reference:System.Windows.Forms.dll",
        "/out:" + str(stage / "AutoDrive.exe"),
        ROOT / "tools/studio_g/AutoDrive.cs",
    )
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    archive = out / "AutoDrive-Studio-R2.3-G-Windows-x64.zip"
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for f in sorted(stage.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(stage.parent))
    clean = work / "clean test"
    with zipfile.ZipFile(archive) as z:
        z.extractall(clean)
    os.environ.pop("PYTHONHOME", None)
    os.environ.pop("PYTHONPATH", None)
    os.environ["PATH"] = (
        os.environ["SystemRoot"] + "\\System32;" + os.environ["SystemRoot"]
    )
    call(clean / "AutoDrive/AutoDrive.exe", "--smoke", cwd=clean, timeout=270)
    print(
        archive,
        archive.stat().st_size,
        hashlib.sha256(archive.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Build with a Windows x64 runner.")
    assemble()

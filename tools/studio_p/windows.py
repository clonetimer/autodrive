"""Build a Windows preview ZIP and exercise both routes from its extracted EXE."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSET = "https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip"
DIGEST = "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"


def call(*cmd, **kw):
    print(">", *cmd, flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def smoke_environment(parent):
    # Windows key lookup is case-insensitive only until os.environ is copied.
    env = {name.upper(): value for name, value in parent.items()}
    for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONOPTIMIZE", "VIRTUAL_ENV"):
        env.pop(key, None)
    root = env.get("SYSTEMROOT") or env["WINDIR"]
    env["PATH"] = root + "\\System32;" + root
    return env


def assemble(edition="P"):
    if edition not in ("P", "R"):
        raise ValueError("Unknown Studio edition")
    work = Path(os.environ["RUNNER_TEMP"]) / "adp"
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
    candidates = {
        p.resolve(strict=True)
        for p in (work / "py").rglob("python.exe")
        if (p.parent / "Lib" / "os.py").exists()
    }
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
        ROOT / "tools/studio_p/windows.txt",
    )
    assets = work / "assets.zip"
    call("curl.exe", "--fail", "--location", "--retry", "4", "--output", assets, ASSET)
    with assets.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != DIGEST:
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
            "runs",
            "test_*.py",
            "*.md",
            "install_studio.*",
            "start_studio.*",
        ),
    )
    shutil.copyfile(ROOT / "LICENSE", stage / "LICENSE")
    shutil.copyfile(ROOT / f"tools/studio_{edition.lower()}/START.txt", stage / "START.txt")
    preview = 2 if edition == "R" else 1
    if edition == "R":
        call(
            sys.executable,
            ROOT / "tools/studio_course/build.py",
            "--html",
            stage / "AutoDrive-Driving-Lab-R3.html",
        )
    version = f"R2.3-{edition} Preview {preview}\n" + os.environ["GITHUB_SHA"] + "\n"
    (stage / "VERSION.txt").write_text(version, encoding="utf-8")
    call(
        Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe",
        "/nologo",
        "/target:exe",
        "/platform:x64",
        f"/define:STUDIO_{edition}",
        "/codepage:65001",
        "/reference:System.Windows.Forms.dll",
        "/out:" + str(stage / "AutoDrive.exe"),
        ROOT / "tools/studio_p/AutoDrive.cs",
    )
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    archive = out / f"AutoDrive-Studio-R2.3-{edition}-Preview.{preview}-Windows-x64.zip"
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for f in sorted(stage.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(stage.parent))
    clean = work / "clean test"
    with zipfile.ZipFile(archive) as z:
        z.extractall(clean)
    if (clean / "AutoDrive/VERSION.txt").read_text(encoding="utf-8") != version:
        raise RuntimeError("Unexpected build revision")
    env = smoke_environment(os.environ)
    exe = clean / "AutoDrive/AutoDrive.exe"
    call(exe, "--smoke", cwd=clean, env=env, timeout=300)
    call(exe, "--smoke", "--long", cwd=clean, env=env, timeout=900)
    if edition == "R":
        # Exercise R on the long-road path. Short routes deliberately share Q.
        call(
            clean / "AutoDrive/runtime/python.exe", "-s",
            clean / "AutoDrive/studio/smoke_drive.py", "--long", "--planner", "R",
            cwd=clean, env=env, timeout=900,
        )
    with archive.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    print(archive, archive.stat().st_size, digest)
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"sha256={digest}\n")
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(f"Verified {archive.name} ({os.environ['GITHUB_SHA']})\n\n")
            summary.write(f"Short and 5 km drives passed. SHA-256 `{digest}`\n")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Build with a Windows x64 runner.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--edition", choices=("P", "R"), default="P")
    assemble(parser.parse_args().edition)

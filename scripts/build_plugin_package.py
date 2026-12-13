"""Stage the Windows plugin offline from repository sources and pinned wheels."""
import argparse
import hashlib
import os
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/data-expert"
WHEELS = ROOT / "assets/wheels-win64"


def _safe_target(root, name):
    member = PureWindowsPath(name)
    if member.anchor or ".." in member.parts or ":" in name:
        raise ValueError(f"Invalid wheel path {name}")
    return root.joinpath(*member.parts)


def unpack(wheel, vendor):
    with zipfile.ZipFile(wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = entry.filename
            if ".data/" in name:
                group, _, name = name.split(".data/", 1)[1].partition("/")
                if group not in {"purelib", "platlib"}:
                    continue
            target = _safe_target(vendor, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def stage(folder):
    for name in ("index.js", "README.md", "cordis.patch.yml"):
        shutil.copyfile(PLUGIN / name, folder / name)
    shutil.copytree(PLUGIN / "locale", folder / "locale")
    package = json.loads((PLUGIN / "package.json").read_bytes())
    package.pop("scripts", None)
    (folder / "package.json").write_text(json.dumps(package, indent=2), encoding="utf8")
    for name in ("ba_da_engine", "contracts", "domain_packs", "assets/vendor", ".dsh/skills"):
        dest = folder / "skills" if name == ".dsh/skills" else folder / "engine" / name
        shutil.copytree(ROOT / name, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    wheels = json.loads((PLUGIN / "wheels.json").read_bytes())
    for name, digest in wheels.items():
        wheel = WHEELS / name
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wheel checksum mismatch {name}")
        unpack(wheel, folder / "vendor")
    files = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(folder.rglob("*")) if p.is_file()}
    manifest = dict(version=package["version"], pythonWheels=wheels, files=files)
    (folder / "package-integrity.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")


def build_package(destination):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / "package"
        package.mkdir()
        stage(package)
        npm = [os.environ["NODE_EXE"], os.environ["NPM_CLI"]] if os.environ.get("NPM_CLI") else [shutil.which("npm")]
        if not npm[0]:
            raise RuntimeError("npm is required to produce the plugin archive")
        output = subprocess.check_output([*npm, "pack", "--offline", "--ignore-scripts", "--json",
                                          "--cache", str(Path(tmp) / "cache"),
                                          "--pack-destination", str(destination)], cwd=package)
        return destination / json.loads(output)[0]["filename"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    print(build_package(parser.parse_args().out_dir))

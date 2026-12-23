"""Build build/api.zip for App Service: the API, the built web app and a requirements.txt
from the lock file. Needs uv and Node.js (npm).

    uv run --project api python scripts/package_api.py
"""
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_web() -> Path:
    web = ROOT / "web"
    npm = shutil.which("npm")  # npm.cmd on Windows, which "npm" alone does not find
    if npm is None:
        raise SystemExit("npm was not found. Install Node.js LTS, then open a new terminal.")
    if not (web / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=web, check=True)
    subprocess.run([npm, "run", "build"], cwd=web, check=True)
    return web / "dist"


def main() -> None:
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    requirements = build / "requirements.txt"
    subprocess.run(
        ["uv", "export", "--project", str(ROOT / "api"), "--frozen", "--no-dev",
         "--no-emit-project", "--quiet", "--output-file", str(requirements)],
        check=True,
    )
    dist = build_web()
    package = build / "api.zip"
    api = ROOT / "api"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as out:
        out.write(requirements, "requirements.txt")
        for folder in ("app", "migrations"):
            for path in sorted((api / folder).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    out.write(path, path.relative_to(api).as_posix())
        for path in sorted(dist.rglob("*")):
            if path.is_file():
                out.write(path, f"web/{path.relative_to(dist).as_posix()}")
    print(f"Wrote {package}")


if __name__ == "__main__":
    main()

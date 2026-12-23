"""Build build/api.zip for App Service: the app and a requirements.txt from the lock file.

    uv run --project api python scripts/package_api.py
"""
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    requirements = build / "requirements.txt"
    subprocess.run(
        ["uv", "export", "--project", str(ROOT / "api"), "--frozen", "--no-dev",
         "--no-emit-project", "--quiet", "--output-file", str(requirements)],
        check=True,
    )
    package = build / "api.zip"
    api = ROOT / "api"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as out:
        out.write(requirements, "requirements.txt")
        for folder in ("app", "migrations"):
            for path in sorted((api / folder).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    out.write(path, path.relative_to(api).as_posix())
    print(f"Wrote {package}")


if __name__ == "__main__":
    main()

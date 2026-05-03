import json
import subprocess
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT_DIR / "artifacts"
IMPLEMENTATIONS_DIR = ARTIFACTS_DIR / "implementations"
MANIFEST_PATH = ROOT_DIR / "implementations.json"


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def ensure_clone(spec: dict) -> Path:
    repo_dir = IMPLEMENTATIONS_DIR / spec["name"] / "src"
    repo_dir.parent.mkdir(parents=True, exist_ok=True)

    if not repo_dir.exists():
        run(["git", "clone", spec["repo_url"], str(repo_dir)])

    run(["git", "fetch", "--all", "--tags"], cwd=repo_dir)
    run(["git", "checkout", spec["rev"]], cwd=repo_dir)
    return repo_dir


def ensure_python_env(name: str, repo_dir: Path, editable: bool) -> None:
    venv_dir = IMPLEMENTATIONS_DIR / name / "venv"
    if not venv_dir.exists():
        run([sys.executable, "-m", "venv", str(venv_dir)])

    python_bin = venv_dir / "bin" / "python"
    run([str(python_bin), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])
    install_target = "." if editable else str(repo_dir)
    run([str(python_bin), "-m", "pip", "install", install_target], cwd=repo_dir)


def ensure_native_build(name: str, repo_dir: Path, build: dict) -> None:
    command = build["command"]
    run(command, cwd=repo_dir)


def main() -> None:
    IMPLEMENTATIONS_DIR.mkdir(parents=True, exist_ok=True)
    specs = json.loads(MANIFEST_PATH.read_text())
    for spec in specs:
        repo_dir = ensure_clone(spec)
        if spec["kind"] == "python":
            ensure_python_env(spec["name"], repo_dir, editable=spec["install"].get("editable", False))
        elif spec["kind"] == "native":
            ensure_native_build(spec["name"], repo_dir, build=spec["build"])
        else:
            raise ValueError(f"Unsupported implementation kind: {spec['kind']}")


if __name__ == "__main__":
    main()

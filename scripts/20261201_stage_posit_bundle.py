"""Stage and verify an allowlisted Posit Connect Enterprise deployment bundle."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_JSON = "registry_bundles/cpf_fcv_reviewer_public_guardrails_v1.1.0.json"
REGISTRY_SHA = "registry_bundles/cpf_fcv_reviewer_public_guardrails_v1.1.0.sha256"
FORBIDDEN_SUFFIXES = frozenset({".key", ".pem", ".p12", ".pfx", ".crt", ".cer", ".docx", ".pdf", ".pyc", ".pyo"})
FORBIDDEN_NAMES = frozenset({".env", ".git", "tests", "__pycache__"})


def _safe_reset_dir(dest: Path, repo_root: Path) -> None:
    resolved_dest = dest.resolve()
    resolved_root = repo_root.resolve()
    if resolved_dest == resolved_root or (
        resolved_root in resolved_dest.parents and resolved_dest.name != "posit-stage"
    ):
        # Allow temp directories or explicit output/posit-stage destinations only.
        if "posit-stage" not in resolved_dest.parts and "tmp" not in str(resolved_dest).lower():
            raise ValueError(f"Refusing to clear unsafe destination: {dest}")
    if resolved_dest.exists():
        try:
            shutil.rmtree(resolved_dest)
        except PermissionError:
            # OneDrive directory sync locks can block rmdir; delete files in place instead.
            for item in sorted(resolved_dest.rglob("*"), reverse=True):
                if item.is_file() or item.is_symlink():
                    item.unlink()
                elif item.is_dir():
                    try:
                        item.rmdir()
                    except OSError:
                        pass
    resolved_dest.mkdir(parents=True, exist_ok=True)


def stage_posit_bundle(repo_root: Path, dest: Path) -> dict[str, object]:
    """Copy only allowlisted runtime files into dest and verify integrity/cleanliness."""
    _safe_reset_dir(dest, repo_root)

    # 1. Root entrypoint and Posit requirements
    shutil.copy2(repo_root / "connect_app.py", dest / "connect_app.py")
    shutil.copy2(repo_root / "requirements-posit.txt", dest / "requirements.txt")

    # 2. Application package (excluding caches)
    src_pkg = repo_root / "src" / "cpf_fcv_reviewer"
    dst_pkg = dest / "src" / "cpf_fcv_reviewer"
    shutil.copytree(
        src_pkg,
        dst_pkg,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store"),
    )

    # 3. Prompt templates
    prompts_dst = dest / "prompts"
    prompts_dst.mkdir(parents=True, exist_ok=True)
    for prompt_file in sorted((repo_root / "prompts").glob("*.md")):
        shutil.copy2(prompt_file, prompts_dst / prompt_file.name)

    # 4. Approved public registry bundle and checksum
    reg_dst = dest / "registry_bundles"
    reg_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo_root / REGISTRY_JSON, dest / REGISTRY_JSON)
    shutil.copy2(repo_root / REGISTRY_SHA, dest / REGISTRY_SHA)

    expected_sha = (dest / REGISTRY_SHA).read_text(encoding="utf-8").strip().lower()
    actual_sha = hashlib.sha256((dest / REGISTRY_JSON).read_bytes()).hexdigest().lower()
    if actual_sha != expected_sha:
        raise ValueError("Staged registry bundle SHA-256 mismatch.")

    # 5. Cleanliness scan
    staged_files: list[str] = []
    total_bytes = 0
    for item in sorted(dest.rglob("*")):
        rel = item.relative_to(dest)
        if item.is_dir() and not any(item.iterdir()):
            continue
        if any(
            part in FORBIDDEN_NAMES or part.startswith(".env.")
            for part in rel.parts
        ):
            raise ValueError(f"Forbidden staged entry found: {rel}")
        if item.is_file():
            if item.suffix.lower() in FORBIDDEN_SUFFIXES:
                raise ValueError(f"Forbidden staged file suffix: {rel}")
            staged_files.append(rel.as_posix())
            total_bytes += item.stat().st_size

    return {
        "dest": str(dest),
        "file_count": len(staged_files),
        "total_bytes": total_bytes,
        "registry_sha256": actual_sha,
        "files": staged_files,
    }


def verify_staged_import(dest: Path, registry_sha: str) -> str:
    """Import connect_app from the staged folder and hit /health."""
    env = {
        **os.environ,
        "APP_ENV": "production",
        "ALLOW_VOLATILE_PROTOTYPE": "true",
        "MODEL_PROVIDER": "mai_posit",
        "RESEARCH_PROVIDER": "institutional",
        "START_BACKGROUND_RUNS": "false",
        "REGISTRY_BUNDLE_PATH": REGISTRY_JSON,
        "REGISTRY_BUNDLE_SHA256": registry_sha,
    }
    code = (
        "import connect_app; "
        "resp = connect_app.app.test_client().get('/health'); "
        "assert resp.status_code == 200, resp.status_code; "
        "print(resp.get_data(as_text=True).strip())"
    )
    completed = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=str(dest),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Staged import verification failed:\n{completed.stdout}\n{completed.stderr}"
        )
    return completed.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage Posit Connect bundle.")
    parser.add_argument(
        "--dest",
        type=Path,
        default=REPO_ROOT / "output" / "posit-stage",
        help="Destination directory for staged bundle.",
    )
    args = parser.parse_args()
    summary = stage_posit_bundle(REPO_ROOT, args.dest)
    health_json = verify_staged_import(args.dest, str(summary["registry_sha256"]))
    print(f"Staged {summary['file_count']} files ({summary['total_bytes']} bytes) to {summary['dest']}")
    print(f"Registry SHA-256 verified: {summary['registry_sha256']}")
    print(f"Staged /health check: {health_json}")


if __name__ == "__main__":
    main()

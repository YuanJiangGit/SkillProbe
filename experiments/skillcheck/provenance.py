"""Fingerprint executable code and per-run data without copying session secrets."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return digest(
        json.dumps(
            data, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    )


def environment(config):
    revision = os.getenv("SKILLPROBE_REVISION")
    if not revision:
        try:
            revision = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=ROOT,
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            revision = "unavailable"
    files = [ROOT / "SkillCheck_entry.py", ROOT / "experiments/common.py"]
    for part in (
        "skillcheck",
        "evaluation",
        "execution",
        "generation",
        "property_model",
        "contract_model",
    ):
        files.extend(
            p
            for p in (ROOT / "experiments" / part).rglob("*")
            if p.suffix in (".py", ".txt", ".mjs", ".json") and p.is_file()
        )
    archive = ROOT / "experiments/subjects_raw_only_balanced.zip"
    return dict(
        revision=revision,
        python=sys.version.split()[0],
        random_seed=config.random_seed,
        code_sha256=canonical(
            {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
        ),
        prepared_zip_sha256=digest(archive.read_bytes()) if archive.is_file() else None,
    )


def record_session(execution, trace, method_out, test_id):
    session = Path(execution.get("_openclaw", {}).get("session_path") or "")
    if session.is_file():
        raw = session.read_bytes()
        fingerprint = digest(raw)
        if trace.get("session_sha256", fingerprint) != fingerprint:
            raise ValueError("Session changed during observation")
        trace["session_sha256"] = fingerprint
        if os.getenv("SKILLPROBE_ARCHIVE_SESSIONS") == "1":
            directory = method_out / "sessions"
            directory.mkdir(mode=0o700, exist_ok=True)
            dest = directory / (test_id + ".jsonl")
            with dest.open("xb") as f:
                dest.chmod(0o600)
                f.write(raw)


def snapshot(root):
    patterns = ["properties/*.json", "methods/*/*.json", "methods/*/sessions/*.jsonl"]
    patterns.extend(
        f"methods/*/{folder}/*.json"
        for folder in ("tests", "judgments", "executions", "traces")
    )
    return {
        str(p.relative_to(root)): digest(p.read_bytes())
        for pattern in patterns
        for p in sorted(root.glob("run_*/subjects/*/" + pattern))
        if p.is_file() and not p.is_symlink()
    }


def verify(root):
    manifest = json.loads((root / "run_manifest.json").read_bytes())
    stored = manifest["provenance"]["files"]
    actual = snapshot(root)
    if not stored or actual != stored:
        raise ValueError(
            "Missing or changed run files: "
            + str(
                sorted(
                    k
                    for k in actual.keys() | stored.keys()
                    if actual.get(k) != stored.get(k)
                )
            )
        )
    inputs = json.loads((root / "run_inputs.json").read_bytes())
    if canonical(inputs) != manifest["run_inputs_sha256"]:
        raise ValueError("Run input fingerprint mismatch")
    return manifest["run_inputs_sha256"], len(actual)


if __name__ == "__main__":
    print(verify(Path(sys.argv[1])))

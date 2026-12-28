"""Scan tracked files without printing secret values or sending them to validators."""

import json
from pathlib import Path
import re
import subprocess
import sys


def known_fixture(path, line):
    if path.as_posix() in {
        "app/retrieval/model.py",
        "app/retrieval/benchmark_models.py",
        "evaluation/encoders.py",
    }:
        return re.fullmatch(r'(?:else )?"(?:[a-f0-9]{40}|[a-f0-9]{64})",?', line)
    if path.parts[0] == "tests":
        return re.fullmatch(
            r'(?:patch\.dict\(os\.environ, ENABLE_FREE_LLM="true", )?'
            r'"?(?:GROQ|GEMINI|OPENROUTER)_API_KEY"?(?:=|: )"(?:mock|sample|test)"\)?,?',
            line,
        )
    return False


def main():
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    blocked = [
        p
        for p in paths
        if any(
            part in {".venv", ".model", "node_modules", ".runtime", "dist"}
            for part in Path(p).parts
        )
        or (Path(p).name.startswith(".env") and Path(p).name != ".env.example")
        or p.endswith((".pem", ".key", ".p12", ".dump", ".onnx"))
    ]
    for item in blocked:
        print("Excluded path", item)
    result = json.loads(
        subprocess.check_output(["detect-secrets", "scan", "--no-verify"])
    )
    failed = bool(blocked)
    for filename, findings in result["results"].items():
        path = Path(filename)
        lines = path.read_text(encoding="utf8").splitlines()
        for finding in findings:
            n = finding["line_number"]
            if not known_fixture(path, lines[n - 1].strip()):
                print(filename, n, finding["type"])
                failed = True
    if failed:
        sys.exit("Review flagged files before publishing.")
    print("Tracked file scan passed.")


if __name__ == "__main__":
    main()

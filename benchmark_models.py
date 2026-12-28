"""Pinned CPU models for reranking and offline evaluation."""

import hashlib
from pathlib import Path
import httpx

FILES = {
    "ms-marco-MiniLM-L-6-v2": (
        "a09144355adeed5f58c8ed011d209bf8ee5a1fec",
        "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe",
        "688882a79f44442ddc1f60d70334a7ff5df0fb47",
    ),
    "paraphrase-MiniLM-L3-v2": (
        "4b544e74dfc3256b2b56849ea5d7064fee1ac846",
        "b190f50dd46296b9895ae8f274c3455762d08610f8788f4a9bd15019f4f7160c",
        "327401998c676bd2d7c625039113b0577ea49fe7",
    ),
}


def download(names=None):
    for name, (revision, sha, blob) in FILES.items():
        if names is not None and name not in names:
            continue
        folder = Path(".model") / name
        folder.mkdir(parents=True, exist_ok=True)
        for filename in ("tokenizer.json", "onnx/model_quantized.onnx"):
            path = folder / Path(filename).name
            data = (
                path.read_bytes()
                if path.exists()
                else httpx.get(
                    f"https://huggingface.co/Xenova/{name}/resolve/{revision}/{filename}",
                    follow_redirects=True,
                    timeout=90,
                )
                .raise_for_status()
                .content
            )
            if filename.endswith("json"):
                ok = (
                    hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
                    == blob
                )
            else:
                ok = hashlib.sha256(data).hexdigest() == sha
            if not ok:
                raise ValueError(name)
            path.write_bytes(data)
            print(name, path.name, len(data))


if __name__ == "__main__":
    download()

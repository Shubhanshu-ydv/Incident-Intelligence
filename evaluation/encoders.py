"""Pinned comparison models. Never write experimental embeddings to the live index."""

import hashlib
import json
from pathlib import Path

import httpx
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.retrieval.model import embed

BGE = "bge-small-en-v1.5"
E5 = "multilingual-e5-small"
MMARCO = "mmarco-mMiniLMv2-L12-H384-v1"
MINILM = "all-MiniLM-L6-v2"
ASSETS = {
    BGE: (
        "Xenova",
        "ea104dacec62c0de699686887e3f920caeb4f3e3",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    ),
    E5: (
        "Xenova",
        "761b726dd34fb83930e26aab4e9ac3899aa1fa78",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
    MMARCO: (
        "cross-encoder",
        "1427fd652930e4ba29e8149678df786c240d8825",
        "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
        "6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
    ),
}


def asset(name, token):
    org, revision, tokenizer_sha, model_sha = ASSETS[name]
    file = (
        "onnx/model_quint8_avx2.onnx" if name == MMARCO else "onnx/model_quantized.onnx"
    )
    remote = "tokenizer.json" if token else file
    path = Path(".model") / name / Path(remote).name
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (
        path.read_bytes()
        if path.exists()
        else httpx.get(
            f"https://huggingface.co/{org}/{name}/resolve/{revision}/{remote}",
            follow_redirects=True,
            timeout=180,
        )
        .raise_for_status()
        .content
    )
    if hashlib.sha256(raw).hexdigest() != (tokenizer_sha if token else model_sha):
        raise ValueError(f"Checksum mismatch for {path}")
    if not path.exists():
        path.write_bytes(raw)
    return path


def encoder(name):
    if name == MINILM:
        return lambda texts, query=False: np.asarray(embed(texts), dtype=np.float32)
    tok = Tokenizer.from_file(str(asset(name, True)))
    tok.enable_truncation(max_length=512)
    tok.enable_padding(pad_id=tok.token_to_id("<pad>") or 0)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    model = ort.InferenceSession(
        str(asset(name, False)), opts, providers=["CPUExecutionProvider"]
    )
    keys = {
        "input_ids": "ids",
        "attention_mask": "attention_mask",
        "token_type_ids": "type_ids",
    }

    def encode(texts, query=False):
        if name == E5:
            texts = [("query: " if query else "passage: ") + t for t in texts]
        if name == BGE and query:
            texts = [
                "Represent this sentence for searching relevant passages: " + t
                for t in texts
            ]
        batch = tok.encode_batch(texts)
        inputs = {
            item.name: np.asarray(
                [getattr(t, keys[item.name]) for t in batch], dtype=np.int64
            )
            for item in model.get_inputs()
        }
        output = model.run(None, inputs)[0]
        if name == MMARCO:
            return output.reshape(-1)
        if name == BGE:
            vectors = output[:, 0]
        else:
            mask = inputs["attention_mask"][:, :, None].astype(np.float32)
            vectors = (output * mask).sum(1) / mask.sum(1)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    return encode


def documents():
    folder = Path("data/resolution_outcomes")

    def read(file):
        return json.loads((folder / f"{file}.json").read_bytes())

    events = {r["incident_id"]: r["episode"] for r in read("context")}
    verified = {r["incident_id"] for r in read("resolutions") if r["verified"]}
    return [
        dict(
            id=r["incident_id"],
            service=r["affected_system"],
            event=events[r["incident_id"]],
            text=". ".join([r["title"], *r["symptoms"], r["description"]]),
            pair=". ".join([r["affected_system"], *r["symptoms"]]),
        )
        for r in sorted(read("incidents"), key=lambda x: x["incident_id"])
        if r["incident_id"] in verified and r["status"] == "Resolved"
    ]


def index(name, rows, encode):
    docs = [r["text"] for r in rows]
    key = hashlib.sha256(
        json.dumps([name, ASSETS.get(name), docs]).encode()
    ).hexdigest()
    cache = Path("evaluation/cache") / f"{key}.npy"
    cache.parent.mkdir(exist_ok=True)
    if not cache.exists():
        vectors = np.concatenate(
            [encode(docs[i : i + 24]) for i in range(0, len(docs), 24)]
        )
        if vectors.shape != (len(rows), 384) or not np.isfinite(vectors).all():
            raise ValueError("Invalid document embeddings")
        np.save(cache, vectors)
    return np.load(cache, allow_pickle=False)


if __name__ == "__main__":
    rows = documents()
    for name in (MINILM, BGE, E5):
        print(name, index(name, rows, encoder(name)).shape, flush=True)
    print(
        "Multilingual cross-encoder", encoder(MMARCO)([("Fees", "Tuition fees")]).shape
    )

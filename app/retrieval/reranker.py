"""Optional local cross encoder. No downloads on the request path."""

from functools import lru_cache
import os
import logging
import hashlib
from pathlib import Path
import numpy as np
from app.retrieval.benchmark_models import FILES


def model(name):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    folder = Path(".model") / name
    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tok.enable_padding()
    tok.enable_truncation(max_length=192)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(
        str(folder / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"]
    )

    def infer(x):
        enc = tok.encode_batch(x)
        inputs = {
            i.name: np.array(
                [
                    getattr(
                        t,
                        (
                            "ids"
                            if i.name == "input_ids"
                            else (
                                "type_ids"
                                if i.name == "token_type_ids"
                                else "attention_mask"
                            )
                        ),
                    )
                    for t in enc
                ],
                dtype=np.int64,
            )
            for i in sess.get_inputs()
        }
        out = sess.run(None, inputs)[0]
        if out.ndim == 2:
            return out.ravel()
        vec = (out * inputs["attention_mask"][:, :, None]).sum(1)
        return vec / np.linalg.norm(vec, axis=1, keepdims=True)

    return infer


@lru_cache(maxsize=1)
def encoder():
    name = "ms-marco-MiniLM-L-6-v2"
    directory = Path(".model") / name
    if not directory.is_dir():
        return None
    _, digest, blob = FILES[name]
    binary = (directory / "model_quantized.onnx").read_bytes()
    contents = (directory / "tokenizer.json").read_bytes()
    if (
        hashlib.sha256(binary).hexdigest() != digest
        or hashlib.sha1(f"blob {len(contents)}\0".encode() + contents).hexdigest()
        != blob
    ):
        raise ValueError("Unexpected model")
    return model(name)


def rerank(query, rows, threshold):
    if os.getenv("II_RERANK", "true").lower() != "true":
        return False
    slots = [i for i, r in enumerate(rows) if r["score"] >= threshold][:10]
    if not slots:
        return False
    try:
        infer = encoder()
        if infer is None:
            return False
        candidates = [rows[i] for i in slots]
        pairs = [
            (
                query,
                ". ".join(
                    [
                        r.get("affected_system") or "",
                        *(r.get("symptoms") or [r["title"]]),
                    ]
                ),
            )
            for r in candidates
        ]
        scores = infer(pairs)
        if not np.isfinite(scores).all():
            return False
        for candidate, score in zip(candidates, scores):
            candidate["relevance"] = float(score)
        order = np.argsort(-scores, kind="stable")
        for slot, i in zip(slots, order):
            rows[slot] = candidates[i]
        return True
    except Exception as exc:
        logging.warning("Local reranker unavailable (%s)", type(exc).__name__)
        return False

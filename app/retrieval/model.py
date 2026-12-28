from pathlib import Path
import httpx
import hashlib
from functools import lru_cache

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
folder = Path(".model")


def download():
    folder.mkdir(exist_ok=True)
    for file in ["tokenizer.json", "onnx/model_quint8_avx2.onnx"]:
        dest = folder / Path(file).name
        digest = (
            "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"
            if file.endswith(".json")
            else "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"
        )
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
            continue
        r = httpx.get(
            "https://huggingface.co/" + MODEL + "/resolve/main/" + file,
            follow_redirects=True,
            timeout=120,
        )
        if r.status_code != 200:
            raise RuntimeError(str(r.status_code))
        if hashlib.sha256(r.content).hexdigest() != digest:
            raise ValueError("Unexpected model revision")
        dest.write_bytes(r.content)


@lru_cache(maxsize=1)
def runtime():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tok.enable_padding()
    tok.enable_truncation(max_length=256)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return tok, ort.InferenceSession(
        str(folder / "model_quint8_avx2.onnx"), opts, providers=["CPUExecutionProvider"]
    )


def embed(texts):
    import numpy as np

    tok, session = runtime()
    batch = tok.encode_batch(texts)
    inputs = {
        key: np.array([getattr(t, attr) for t in batch], dtype=np.int64)
        for key, attr in [
            ("input_ids", "ids"),
            ("attention_mask", "attention_mask"),
            ("token_type_ids", "type_ids"),
        ]
    }
    vec = (session.run(None, inputs)[0] * inputs["attention_mask"][:, :, None]).sum(
        axis=1
    )
    return (vec / np.linalg.norm(vec, axis=1, keepdims=True)).round(7).tolist()


if __name__ == "__main__":
    download()
    print(len(embed(["test"])[0]))

"""Local multilingual sentence embeddings through fastembed (ONNX, CPU, no key, no network once cached).

Two candidates, chosen by the retrieval eval:
  e5     intfloat/multilingual-e5-small (registered as a fastembed custom model; uses the
         "query: " / "passage: " prefixes it was trained with; mean pooling)
  minilm sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (built into fastembed)

The model files live in KT_MODEL_DIR (default data/models, git-ignored); the Docker build
downloads the chosen one there so the container runs offline.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Iterable

import numpy as np

from ..config import ROOT

MODEL_DIR = Path(os.environ.get("KT_MODEL_DIR", ROOT / "data" / "models"))

MODELS = {
    "e5": {
        "name": "intfloat/multilingual-e5-small",
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
    },
    "minilm": {
        "name": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "query_prefix": "",
        "passage_prefix": "",
    },
}

_lock = threading.Lock()
_loaded: dict = {}
_registered = False
_warming: set = set()


def ready(key: str) -> bool:
    """True when a query can be embedded without waiting for the model to load."""
    return key in _loaded


def warm_in_background(key: str) -> None:
    """Load the model once on a side thread (it can take many seconds, or fail offline)."""
    if key in _loaded or key in _warming:
        return
    _warming.add(key)

    def work() -> None:
        try:
            embed_query(key, "warm up")
        except Exception:  # noqa: BLE001 - keyword search keeps working without it
            pass
        finally:
            _warming.discard(key)

    threading.Thread(target=work, name=f"warm-{key}", daemon=True).start()


def _register_e5() -> None:
    global _registered
    if _registered:
        return
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    known = {m["model"] for m in TextEmbedding.list_supported_models()}
    if MODELS["e5"]["name"] not in known:
        TextEmbedding.add_custom_model(
            model=MODELS["e5"]["name"],
            pooling=PoolingType.MEAN,
            normalization=True,
            sources=ModelSource(hf="intfloat/multilingual-e5-small"),
            dim=384,
            model_file="onnx/model.onnx",
        )
    _registered = True


def get_model(key: str):
    """Load (once) and return the fastembed model for 'e5' or 'minilm'."""
    with _lock:
        if key in _loaded:
            return _loaded[key]
        from fastembed import TextEmbedding

        if key == "e5":
            _register_e5()
        offline = os.environ.get("KT_EMBED_OFFLINE") == "1"
        threads = int(os.environ.get("KT_EMBED_THREADS") or 0) or None  # the ingest caps it at 2
        model = TextEmbedding(model_name=MODELS[key]["name"], cache_dir=str(MODEL_DIR),
                              local_files_only=offline, threads=threads)
        _loaded[key] = model
        return model


def unload(key: str) -> None:
    """Free a loaded model (the book ingest keeps one model in memory at a time)."""
    import gc

    with _lock:
        _loaded.pop(key, None)
    gc.collect()


def _normalise(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


def embed_passages(key: str, texts: Iterable[str], batch_size: int = 32) -> np.ndarray:
    prefix = MODELS[key]["passage_prefix"]
    # 32 at most; the bounded ingest uses 8 (long chunks at 32 need about 1.6 GB, at 8 about 1 GB)
    batch_size = min(batch_size, 32, int(os.environ.get("KT_EMBED_BATCH") or 32))
    model = get_model(key)
    texts = list(texts)
    out = np.zeros((len(texts), 0), np.float32)
    parts = []
    for start in range(0, len(texts), batch_size):  # batches of 32: memory stays flat
        chunk = [prefix + t for t in texts[start:start + batch_size]]
        parts.append(np.asarray(list(model.embed(chunk, batch_size=batch_size)), dtype=np.float32))
    if parts:
        out = np.vstack(parts)
    return _normalise(out) if len(out) else out


def embed_query(key: str, text: str) -> np.ndarray:
    prefix = MODELS[key]["query_prefix"]
    vec = next(iter(get_model(key).embed([prefix + text])))
    return _normalise(np.asarray(vec, dtype=np.float32)[None, :])[0]

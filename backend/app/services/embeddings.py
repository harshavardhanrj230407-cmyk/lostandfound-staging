"""Text (384-d) and Image (512-d) embedding service with CLIP/SentenceTransformer + offline deterministic CV/NLP fallback.

In production with downloaded/cached HuggingFace weights (FINDIT_EMBEDDING_BACKEND=transformer),
uses `all-MiniLM-L6-v2` (384-d) and `openai/clip-vit-base-patch32` (512-d).
In `auto` or `deterministic` mode (or offline environments), uses:
- Text: synonym-expanded stemmed unigram + bigram + char-3gram hashed 384-d L2-normalized vector
- Image: real Pillow pixel color-histogram + spatial luminance/color grid + gradient-edge 512-d vector
Both produce L2-normalized vectors matching PostgreSQL pgvector(384) and vector(512) dimensions.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from collections.abc import Iterable
from typing import Any

import numpy as np
from PIL import Image

TEXT_DIM = 384
IMAGE_DIM = 512
logger = logging.getLogger(__name__)
MODEL_LOAD_ERRORS = (ImportError, OSError, RuntimeError, ValueError, ConnectionError)

# Domain-aware synonym normalization so semantic phrasing aligns across lost/found descriptions
SYNONYM_MAP: dict[str, str] = {
    "mobile": "phone",
    "smartphone": "phone",
    "cellphone": "phone",
    "iphone": "apple phone",
    "galaxy": "samsung phone",
    "pixel": "google phone",
    "billfold": "wallet",
    "purse": "wallet",
    "cardholder": "wallet",
    "backpack": "bag",
    "rucksack": "bag",
    "handbag": "bag",
    "satchel": "bag",
    "tote": "bag",
    "luggage": "bag",
    "keychain": "keys",
    "keyring": "keys",
    "fob": "keys",
    "passport": "documents",
    "aadhaar": "documents",
    "license": "documents",
    "licence": "documents",
    "card": "documents",
    "grey": "gray",
    "charcoal": "black",
    "ebony": "black",
    "navy": "blue",
    "crimson": "red",
    "scarlet": "red",
    "maroon": "red",
    "golden": "gold",
    "tan": "brown",
    "leather": "leather",
    "scuffed": "scratch",
    "scratched": "scratch",
    "scratches": "scratch",
    "dented": "dent",
    "cracked": "crack",
    "broken": "crack",
    "mg": "mahatma gandhi",
}

TOKEN_RE = re.compile(r"[a-z0-9]+")


def _stem(tok: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(tok) > 4 and tok.endswith(suffix):
            return tok[: -len(suffix)]
    return tok


def normalize_tokens(text: str) -> list[str]:
    raw_tokens = TOKEN_RE.findall((text or "").lower())
    out: list[str] = []
    for tok in raw_tokens:
        mapped = SYNONYM_MAP.get(tok, tok)
        for part in mapped.split():
            out.append(_stem(part))
    return out


def cosine_similarity(vec_a: list[float] | np.ndarray, vec_b: list[float] | np.ndarray) -> float:
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    if a.size == 0 or b.size == 0 or a.shape != b.shape:
        return 0.0
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na < 1e-8 or nb < 1e-8:
        return 0.0
    sim = float(np.dot(a, b) / (na * nb))
    # Clamp cosine [-1, 1] -> [0, 1]
    return max(0.0, min(1.0, sim))


def average_vectors(vectors: Iterable[list[float]]) -> list[float] | None:
    arrs = [np.asarray(v, dtype=np.float32) for v in vectors if v]
    if not arrs:
        return None
    mean_v = np.mean(arrs, axis=0)
    norm = float(np.linalg.norm(mean_v))
    if norm > 1e-8:
        mean_v = mean_v / norm
    return [round(float(x), 6) for x in mean_v.tolist()]


class EmbeddingService:
    """Computes 384-d text embeddings and 512-d image embeddings."""

    def __init__(self, backend: str = "auto") -> None:
        self._backend = backend
        self._st_model: Any = None
        self._clip_model: Any = None
        self._clip_processor: Any = None
        self._tried_models = False

    def _maybe_load_models(self) -> None:
        if self._tried_models or self._backend == "deterministic":
            return
        self._tried_models = True
        if self._backend in {"transformer", "sentence_transformers"}:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._st_model = SentenceTransformer(
                    "all-MiniLM-L6-v2", local_files_only=(self._backend == "auto")
                )
            except MODEL_LOAD_ERRORS as exc:
                logger.warning(
                    "Text embedding model unavailable (%s); using deterministic fallback.",
                    type(exc).__name__,
                )
                self._st_model = None
            try:
                from transformers import CLIPModel, CLIPProcessor  # type: ignore

                self._clip_processor = CLIPProcessor.from_pretrained(
                    "openai/clip-vit-base-patch32", local_files_only=True
                )  # nosec B615 - local_files_only forbids network downloads.
                self._clip_model = CLIPModel.from_pretrained(
                    "openai/clip-vit-base-patch32", local_files_only=True
                )  # nosec B615 - local_files_only forbids network downloads.
            except MODEL_LOAD_ERRORS as exc:
                logger.warning(
                    "Image embedding model unavailable (%s); using deterministic fallback.",
                    type(exc).__name__,
                )
                self._clip_model = None
                self._clip_processor = None
        elif self._backend == "auto":
            # In 'auto', only load HF models if already locally cached (never stall offline)
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._st_model = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)  # nosec B615 - local_files_only forbids network downloads.
            except MODEL_LOAD_ERRORS as exc:
                logger.warning(
                    "Cached text embedding model unavailable (%s); using deterministic fallback.",
                    type(exc).__name__,
                )
                self._st_model = None

    def embed_text(self, text: str) -> list[float]:
        self._maybe_load_models()
        if self._st_model is not None:
            vec = self._st_model.encode(text, normalize_embeddings=True)
            return [round(float(x), 6) for x in vec.tolist()]

        tokens = normalize_tokens(text)
        vec = np.zeros(TEXT_DIM, dtype=np.float32)

        def _add_feature(feat: str, weight: float) -> None:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % TEXT_DIM
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        for i, tok in enumerate(tokens):
            _add_feature(f"w:{tok}", 2.0)
            if i + 1 < len(tokens):
                _add_feature(f"bi:{tok}_{tokens[i + 1]}", 1.2)
            # Subword character 3-grams handle typos & variants
            padded = f"<{tok}>"
            for j in range(max(0, len(padded) - 2)):
                _add_feature(f"c3:{padded[j : j + 3]}", 0.45)

        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
        return [round(float(x), 6) for x in vec.tolist()]

    def embed_image_bytes(self, image_bytes: bytes) -> list[float]:
        self._maybe_load_models()
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            if self._clip_model is not None and self._clip_processor is not None:
                import torch  # type: ignore

                inputs = self._clip_processor(images=rgb, return_tensors="pt")
                with torch.no_grad():
                    feats = self._clip_model.get_image_features(**inputs)
                    feats = feats / feats.norm(p=2, dim=-1, keepdim=True)
                return [round(float(x), 6) for x in feats[0].cpu().numpy().tolist()]

            # Deterministic 512-d computer vision visual descriptor:
            # 1) 64-bin quantized RGB color histogram (4x4x4) -> 64 dims
            small_hist = rgb.resize((64, 64), Image.Resampling.BILINEAR)
            arr_h = np.asarray(small_hist, dtype=np.float32) / 255.0
            q = np.clip((arr_h * 3.999).astype(np.int32), 0, 3)
            bin_idx = q[:, :, 0] * 16 + q[:, :, 1] * 4 + q[:, :, 2]
            hist = np.bincount(bin_idx.ravel(), minlength=64).astype(np.float32)
            hist /= max(1.0, float(hist.sum()))

            # 2) 8x8 spatial RGB average blocks -> 192 dims
            grid_rgb = (
                np.asarray(rgb.resize((8, 8), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
            )
            spatial_rgb = grid_rgb.reshape(-1)  # 192

            # 3) 16x16 grayscale gradient/edge map -> 256 dims
            gray = (
                np.asarray(
                    rgb.convert("L").resize((17, 17), Image.Resampling.BILINEAR), dtype=np.float32
                )
                / 255.0
            )
            gx = np.abs(gray[:16, 1:] - gray[:16, :16])
            gy = np.abs(gray[1:, :16] - gray[:16, :16])
            edges = np.sqrt(gx * gx + gy * gy).reshape(-1)  # 256

            feat = np.concatenate([hist * 3.0, spatial_rgb, edges], axis=0)
            if feat.shape[0] != IMAGE_DIM:
                raise ValueError("Deterministic image embedding has an unexpected dimension.")
            norm = float(np.linalg.norm(feat))
            if norm > 1e-8:
                feat /= norm
            return [round(float(x), 6) for x in feat.tolist()]

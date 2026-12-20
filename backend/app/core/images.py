"""Secure image ingestion, EXIF/GPS stripping, and document masking.

Every uploaded image passes:
1. Byte-size check (<= 5 MB)
2. Magic-byte signature validation (JPEG, PNG, WEBP only; filename extension ignored)
3. Decompression bomb limit (<= 25 megapixels) + structural decode verification
4. EXIF/GPS/XMP/IPTC metadata stripping (after applying EXIF orientation safely)
5. Document sensitivity check: blurs central ID/card region for 'documents' reports
   or explicit sensitive-document flags, returning a user safety warning.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_PIXELS = 25_000_000
MAX_DIMENSION = 4096

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class ImageValidationError(ValueError):
    """Raised when an uploaded image violates format, size, or safety checks."""


@dataclass(frozen=True)
class ProcessedImage:
    clean_bytes: bytes
    mime_type: str
    sha256_hex: str
    width: int
    height: int
    exif_stripped: bool
    document_masked: bool
    warning: str | None


def detect_image_mime_from_magic(raw: bytes) -> str:
    if len(raw) < 12:
        raise ImageValidationError("Uploaded file is too small to be a valid image.")
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    raise ImageValidationError(
        "Unsupported or spoofed image format (only JPEG, PNG, WEBP allowed)."
    )


def _apply_document_blur_mask(img: Image.Image) -> Image.Image:
    """Mask central ID/card region so sensitive numbers are obscured."""
    w, h = img.size
    left = int(w * 0.10)
    top = int(h * 0.32)
    right = int(w * 0.90)
    bottom = int(h * 0.72)
    if right <= left or bottom <= top:
        return img
    masked = img.copy()
    region = masked.crop((left, top, right, bottom))
    blurred = region.filter(ImageFilter.GaussianBlur(radius=14))
    masked.paste(blurred, (left, top))
    return masked


def process_uploaded_image(
    raw: bytes,
    category: str,
    mask_sensitive_document: bool = False,
) -> ProcessedImage:
    if not raw:
        raise ImageValidationError("Empty file upload.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ImageValidationError("Image exceeds 5 MB maximum upload limit.")

    mime_type = detect_image_mime_from_magic(raw)

    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
    except Image.DecompressionBombError as exc:
        raise ImageValidationError("Image dimensions exceed safety limit.") from exc
    except Exception as exc:
        raise ImageValidationError("Corrupted or invalid image payload.") from exc

    try:
        with Image.open(io.BytesIO(raw)) as img:
            # Apply EXIF orientation before wiping metadata so photos remain upright
            transposed = ImageOps.exif_transpose(img)
            if transposed.width > MAX_DIMENSION or transposed.height > MAX_DIMENSION:
                transposed.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)

            target_mode = (
                "RGBA"
                if (mime_type in {"image/png", "image/webp"} and "A" in transposed.getbands())
                else "RGB"
            )
            converted = transposed.convert(target_mode)

            # Rebuild clean image from raw pixel bytes so ZERO EXIF/XMP/IPTC/GPS chunks survive
            clean_img = Image.frombytes(target_mode, converted.size, converted.tobytes())

            document_masked = False
            warning: str | None = None
            if category == "documents" or mask_sensitive_document:
                clean_img = _apply_document_blur_mask(clean_img)
                document_masked = True
                warning = (
                    "Sensitive document protection applied: central content blurred. "
                    "Never upload unmasked Aadhaar, PAN, passport, or payment card numbers."
                )

            out = io.BytesIO()
            if mime_type == "image/jpeg":
                clean_img.save(out, format="JPEG", quality=88, optimize=True)
            elif mime_type == "image/png":
                clean_img.save(out, format="PNG", optimize=True)
            else:
                clean_img.save(out, format="WEBP", quality=86, method=4)

            clean_bytes = out.getvalue()
            sha = hashlib.sha256(clean_bytes).hexdigest()
            return ProcessedImage(
                clean_bytes=clean_bytes,
                mime_type=mime_type,
                sha256_hex=sha,
                width=clean_img.width,
                height=clean_img.height,
                exif_stripped=True,
                document_masked=document_masked,
                warning=warning,
            )
    except ImageValidationError:
        raise
    except Exception as exc:
        raise ImageValidationError("Failed to sanitize uploaded image.") from exc

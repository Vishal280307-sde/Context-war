"""Local OCR provider abstraction with image quality assessment and rotation handling."""

from __future__ import annotations

import io
import os
import subprocess
import threading
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Optional

OCR_TIMEOUT_S = float(os.getenv("CONTEXT_WAR_OCR_TIMEOUT_S", "30.0"))
MAX_CONCURRENT_OCR = max(1, int(os.getenv("CONTEXT_WAR_MAX_CONCURRENT_OCR", "2")))
_OCR_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_OCR)

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field


class OCRResult(BaseModel):
    text: str = ""
    confidence: Optional[float] = None  # Real mean line confidence (0..1), never fabricated
    line_count: int = 0
    quality_status: str = "good"  # good | low_resolution | blurry | unreadable | timeout | error
    warnings: list[str] = Field(default_factory=list)
    rotation_applied_deg: int = 0
    provider_name: str = "rapidocr_onnxruntime"


def run_subprocess_with_timeout(
    cmd: list[str],
    timeout_s: Optional[float] = None,
    grace_s: float = 2.0,
) -> dict[str, object]:
    """Execute an isolated subprocess with hard timeout, graceful terminate, and forced kill fallback."""
    effective_timeout = OCR_TIMEOUT_S if timeout_s is None else max(0.05, float(timeout_s))
    proc: Optional[subprocess.Popen[bytes]] = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout, stderr = proc.communicate(timeout=effective_timeout)
        return {
            "status": "ok" if proc.returncode == 0 else "error",
            "returncode": proc.returncode,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
            "terminated": False,
            "killed": False,
        }
    except subprocess.TimeoutExpired:
        killed = False
        if proc is not None:
            proc.terminate()
            try:
                proc.communicate(timeout=max(0.05, grace_s))
            except subprocess.TimeoutExpired:
                proc.kill()
                killed = True
                proc.communicate(timeout=max(0.05, grace_s))
        return {
            "status": "timeout",
            "returncode": None,
            "stdout": "",
            "stderr": f"OCR subprocess exceeded timeout ({effective_timeout:.2f}s).",
            "terminated": True,
            "killed": killed,
        }
    except OSError:
        return {
            "status": "error",
            "returncode": None,
            "stdout": "",
            "stderr": "OCR subprocess could not be started.",
            "terminated": False,
            "killed": False,
        }


def _safe_op_counter(name: str) -> None:
    try:
        from .observability import record_op_counter

        record_op_counter(name)
    except Exception:
        pass


def extract_text_with_timeout(
    provider: OCRProvider,
    image_bytes: bytes,
    timeout_s: Optional[float] = None,
) -> OCRResult:
    """Run OCR provider under bounded concurrency semaphore and per-document timeout."""
    effective_timeout = OCR_TIMEOUT_S if timeout_s is None else max(0.05, float(timeout_s))
    acquired = _OCR_SEMAPHORE.acquire(timeout=effective_timeout)
    if not acquired:
        _safe_op_counter("ocr_timeout")
        return OCRResult(
            text="",
            confidence=None,
            line_count=0,
            quality_status="timeout",
            warnings=[f"OCR concurrency queue timed out after {effective_timeout:.1f}s."],
        )
    try:
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(provider.extract_text, image_bytes)
            result = future.result(timeout=effective_timeout)
            _safe_op_counter("ocr_success" if result.quality_status not in {"timeout", "error"} else f"ocr_{result.quality_status}")
            return result
        except FuturesTimeoutError:
            future.cancel()
            _safe_op_counter("ocr_timeout")
            return OCRResult(
                text="",
                confidence=None,
                line_count=0,
                quality_status="timeout",
                warnings=[f"OCR processing exceeded timeout ({effective_timeout:.1f}s)."],
            )
        except Exception:
            _safe_op_counter("ocr_error")
            return OCRResult(
                text="",
                confidence=None,
                line_count=0,
                quality_status="error",
                warnings=["OCR processing failed unexpectedly."],
            )
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    finally:
        _OCR_SEMAPHORE.release()


class OCRProvider(ABC):
    @abstractmethod
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        """Run OCR on raw image bytes and return text, real confidence, and quality signals."""


def _assess_image_quality(img_rgb: Image.Image) -> tuple[str, list[str], float]:
    """Evaluate image resolution and Laplacian sharpness without fabricating OCR confidence."""
    w, h = img_rgb.size
    warnings: list[str] = []
    quality = "good"

    if w < 120 or h < 80:
        warnings.append(f"Image resolution ({w}x{h}) is too small for reliable OCR.")
        quality = "low_resolution"
    elif w < 450 or h < 300:
        warnings.append(f"Low resolution scan ({w}x{h}); human review recommended.")
        quality = "low_resolution"

    gray = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if sharpness < 25.0:
        warnings.append(
            f"Image appears blurry (sharpness={sharpness:.1f}); extracted text requires review."
        )
        quality = "blurry" if quality == "good" else quality

    return quality, warnings, sharpness


def _preprocess_for_ocr(img_rgb: Image.Image) -> np.ndarray:
    """Apply lightweight upscaling and contrast normalization on a copy of the image."""
    w, h = img_rgb.size
    work = img_rgb
    if max(w, h) < 900:
        scale = min(2.5, 900.0 / max(1, max(w, h)))
        work = work.resize((int(w * scale), int(h * scale)), Image.Resampling.BICUBIC)
    work = ImageEnhance.Contrast(work).enhance(1.25)
    return cv2.cvtColor(np.array(work), cv2.COLOR_RGB2BGR)


class RapidOCRProvider(OCRProvider):
    """Locally runnable ONNX-based OCR provider (no external API required)."""

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR

        self._engine = RapidOCR()

    def _run_once(self, bgr_array: np.ndarray) -> tuple[str, Optional[float], int]:
        res, _ = self._engine(bgr_array)
        if not res:
            return "", None, 0
        lines: list[str] = []
        scores: list[float] = []
        for item in res:
            if len(item) >= 3:
                txt = str(item[1]).strip()
                if txt:
                    lines.append(txt)
                    try:
                        scores.append(float(item[2]))
                    except (TypeError, ValueError):
                        pass
        mean_conf = round(sum(scores) / len(scores), 4) if scores else None
        return "\n".join(lines), mean_conf, len(lines)

    def extract_text(self, image_bytes: bytes) -> OCRResult:
        try:
            with Image.open(io.BytesIO(image_bytes)) as opened:
                opened.verify()
            with Image.open(io.BytesIO(image_bytes)) as opened:
                img = ImageOps.exif_transpose(opened).convert("RGB")
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
            return OCRResult(
                text="",
                confidence=None,
                line_count=0,
                quality_status="unreadable",
                warnings=[f"Corrupted or unreadable image: {exc}"],
            )

        quality_status, warnings, _ = _assess_image_quality(img)
        bgr = _preprocess_for_ocr(img)
        best_text, best_conf, best_lines = self._run_once(bgr)
        best_rot = 0

        # If 0-deg yields no lines or very low confidence, probe 90/180/270 rotations
        if best_lines == 0 or (best_conf is not None and best_conf < 0.55):
            for deg in (90, 180, 270):
                rotated = img.rotate(-deg, expand=True)
                rot_bgr = _preprocess_for_ocr(rotated)
                t, c, n = self._run_once(rot_bgr)
                if n > best_lines or (
                    n > 0 and c is not None and (best_conf is None or c > best_conf + 0.08)
                ):
                    best_text, best_conf, best_lines = t, c, n
                    best_rot = deg

        if not best_text.strip():
            if quality_status == "good":
                quality_status = "unreadable"
            warnings.append("OCR could not extract readable text from this image.")
        elif best_conf is not None and best_conf < 0.72:
            warnings.append(f"Low OCR confidence ({best_conf:.2f}); human review recommended.")

        return OCRResult(
            text=best_text,
            confidence=best_conf,
            line_count=best_lines,
            quality_status=quality_status,
            warnings=warnings,
            rotation_applied_deg=best_rot,
        )


_DEFAULT_OCR_PROVIDER: Optional[OCRProvider] = None


def get_ocr_provider() -> OCRProvider:
    global _DEFAULT_OCR_PROVIDER
    if _DEFAULT_OCR_PROVIDER is None:
        _DEFAULT_OCR_PROVIDER = RapidOCRProvider()
    return _DEFAULT_OCR_PROVIDER

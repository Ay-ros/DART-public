"""
Embed QR codes into PDF documents (verification URL on each page).
"""
from __future__ import annotations

import io
from typing import Final, Tuple

import fitz
import qrcode
from qrcode.constants import ERROR_CORRECT_M

QR_PLACEMENT_CHOICES: Final[Tuple[Tuple[str, str], ...]] = (
    ("TOP_RIGHT", "Top right"),
    ("TOP_LEFT", "Top left"),
    ("BOTTOM_RIGHT", "Bottom right"),
    ("BOTTOM_LEFT", "Bottom left"),
    ("CENTER", "Center"),
)

QR_PLACEMENT_DEFAULT = "TOP_RIGHT"
_VALID = {c[0] for c in QR_PLACEMENT_CHOICES}


def normalize_placement(placement: str | None) -> str:
    if placement and placement.upper() in _VALID:
        return placement.upper()
    return QR_PLACEMENT_DEFAULT


def _qr_png_bytes(data: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=4,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _rect_for_placement(page, placement: str, side: float, margin: float) -> fitz.Rect:
    r = page.rect
    w, h = r.width, r.height
    if placement == "TOP_LEFT":
        return fitz.Rect(margin, margin, margin + side, margin + side)
    if placement == "TOP_RIGHT":
        return fitz.Rect(w - margin - side, margin, w - margin, margin + side)
    if placement == "BOTTOM_LEFT":
        return fitz.Rect(margin, h - margin - side, margin + side, h - margin)
    if placement == "BOTTOM_RIGHT":
        return fitz.Rect(w - margin - side, h - margin - side, w - margin, h - margin)
    # CENTER
    cx, cy = w / 2, h / 2
    half = side / 2
    return fitz.Rect(cx - half, cy - half, cx + half, cy + half)


def embed_qr_in_pdf_bytes(pdf_bytes: bytes, qr_payload: str, placement: str) -> bytes:
    """
    Return a new PDF with a QR code stamped on every page.
    Raises on invalid PDF or processing errors.
    """
    placement = normalize_placement(placement)
    png = _qr_png_bytes(qr_payload)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page in doc:
            margin = 36
            side = min(page.rect.width, page.rect.height) * 0.15
            side = max(56, min(side, 120))
            rect = _rect_for_placement(page, placement, side, margin)
            page.insert_image(rect, stream=png)
        return doc.tobytes(deflate=True, garbage=4)
    finally:
        doc.close()

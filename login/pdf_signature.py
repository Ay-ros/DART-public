"""
Stamp drawn/uploaded signatures onto PDF pages (name + date), and render page previews.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Optional

import fitz
from PIL import Image, ImageDraw, ImageFont


MAX_SIGNATURE_UPLOAD_BYTES = 2 * 1024 * 1024
WIDTH_NORM_MIN = 0.12
WIDTH_NORM_MAX = 0.70
DEFAULT_WIDTH_NORM = 0.36


def normalize_signature_png(raw_bytes: bytes) -> bytes:
    """Open any common image and return PNG bytes (RGBA)."""
    if not raw_bytes:
        raise ValueError('Empty signature image')
    if len(raw_bytes) > MAX_SIGNATURE_UPLOAD_BYTES:
        raise ValueError('Signature image must be 2MB or smaller')

    img = Image.open(io.BytesIO(raw_bytes))
    img.load()
    if img.mode not in ('RGBA', 'RGB', 'L', 'LA', 'P'):
        img = img.convert('RGBA')
    elif img.mode == 'P':
        img = img.convert('RGBA')
    elif img.mode in ('RGB', 'L'):
        img = img.convert('RGBA')
    elif img.mode == 'LA':
        img = img.convert('RGBA')

    # Cap very large uploads for stamp quality/size
    max_edge = 1200
    if max(img.size) > max_edge:
        resample = getattr(Image, 'Resampling', Image).LANCZOS
        img.thumbnail((max_edge, max_edge), resample)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def render_pdf_page_png(pdf_bytes: bytes, page_index: int, max_width: int = 1200) -> tuple[bytes, int]:
    """
    Render one PDF page to PNG.
    Returns (png_bytes, page_count). page_index is 0-based.
    """
    doc = fitz.open(stream=pdf_bytes, filetype='pdf')
    try:
        page_count = doc.page_count
        if page_count < 1:
            raise ValueError('PDF has no pages')
        if page_index < 0 or page_index >= page_count:
            raise ValueError(f'Page out of range (1–{page_count})')
        page = doc[page_index]
        zoom = 1.0
        w = page.rect.width
        if w > 0 and max_width > 0:
            zoom = min(2.5, max(1.0, max_width / w))
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes('png'), page_count
    finally:
        doc.close()


def pdf_page_count(pdf_bytes: bytes) -> int:
    doc = fitz.open(stream=pdf_bytes, filetype='pdf')
    try:
        return doc.page_count
    finally:
        doc.close()


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _adobe_datetime_lines(signed_at: datetime) -> tuple[str, str]:
    """Return ('Date: YYYY.MM.DD', \"HH:MM:SS ±HH'MM'\") like Adobe appearance stamps."""
    if signed_at.tzinfo is None:
        signed_at = signed_at.replace(tzinfo=dt_timezone.utc)
    offset = signed_at.utcoffset() or timedelta(0)
    total = int(offset.total_seconds())
    sign = '+' if total >= 0 else '-'
    total = abs(total)
    hours, rem = divmod(total, 3600)
    minutes = rem // 60
    date_line = f"Date: {signed_at.strftime('%Y.%m.%d')}"
    time_line = f"{signed_at.strftime('%H:%M:%S')} {sign}{hours:02d}'{minutes:02d}'"
    return date_line, time_line


def adobe_signature_label(signer_name: str, signed_at: datetime) -> str:
    name = (signer_name or 'Signed').strip()[:120] or 'Signed'
    date_line, time_line = _adobe_datetime_lines(signed_at)
    return f"Digitally signed by\n{name}\n{date_line}\n{time_line}"


def _load_stamp_font(size: int) -> ImageFont.ImageFont:
    candidates = (
        'arial.ttf',
        'Arial.ttf',
        'DejaVuSans.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
        'C:/Windows/Fonts/arial.ttf',
        'C:/Windows/Fonts/segoeui.ttf',
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def compose_adobe_stamp_png(
    sig_png_bytes: bytes,
    signer_name: str,
    signed_at: datetime,
) -> bytes:
    """
    Build one transparent PNG: signature ink on the left, Adobe-style text on the right.
    Embedding this single image keeps preview placement WYSIWYG.
    """
    sig_png_bytes = normalize_signature_png(sig_png_bytes)
    ink = Image.open(io.BytesIO(sig_png_bytes)).convert('RGBA')

    # Work in a stable pixel space so text/ink proportions stay consistent
    target_ink_h = 180
    if ink.height < 1:
        raise ValueError('Invalid signature image')
    scale = target_ink_h / float(ink.height)
    ink_w = max(1, int(round(ink.width * scale)))
    ink_h = max(1, int(round(ink.height * scale)))
    resample = getattr(Image, 'Resampling', Image).LANCZOS
    ink = ink.resize((ink_w, ink_h), resample)

    lines = adobe_signature_label(signer_name, signed_at).split('\n')
    font = _load_stamp_font(22)
    probe = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    line_sizes = []
    max_text_w = 0
    for line in lines:
        bbox = probe.textbbox((0, 0), line, font=font)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        line_sizes.append((tw, th))
        max_text_w = max(max_text_w, tw)

    line_gap = 6
    text_h = sum(h for _, h in line_sizes) + line_gap * (len(lines) - 1)
    gap = max(14, int(ink_w * 0.06))
    total_h = max(ink_h, text_h)
    total_w = ink_w + gap + max_text_w + 4

    canvas = Image.new('RGBA', (total_w, total_h), (0, 0, 0, 0))
    ink_y = (total_h - ink_h) // 2
    canvas.paste(ink, (0, ink_y), ink)

    draw = ImageDraw.Draw(canvas)
    text_x = ink_w + gap
    text_y = (total_h - text_h) // 2
    for (tw, th), line in zip(line_sizes, lines):
        draw.text((text_x, text_y), line, font=font, fill=(17, 17, 17, 255))
        text_y += th + line_gap

    out = io.BytesIO()
    canvas.save(out, format='PNG')
    return out.getvalue()


def embed_signature_in_pdf_bytes(
    pdf_bytes: bytes,
    *,
    page_index: int,
    x_norm: float,
    y_norm: float,
    width_norm: float,
    sig_png_bytes: bytes,
    signer_name: str,
    signed_at: Optional[datetime] = None,
    height_norm: Optional[float] = None,
    precomposed: bool = False,
) -> bytes:
    """
    Insert a signature stamp on one page.

    x_norm/y_norm = top-left of stamp as fraction of page width/height (0–1).
    width_norm = stamp width as fraction of page width.
    height_norm = optional stamp height as fraction of page height (WYSIWYG).
    When height_norm is set (or precomposed=True), sig_png_bytes is the final stamp
    appearance and is placed in that rectangle without re-layout.
    """
    x_norm = _clamp(float(x_norm), 0.0, 1.0)
    y_norm = _clamp(float(y_norm), 0.0, 1.0)

    name = (signer_name or 'Signed').strip()[:120] or 'Signed'
    if signed_at is None:
        from django.utils import timezone
        signed_at = timezone.now()

    use_exact_rect = height_norm is not None or precomposed
    if use_exact_rect:
        # Keep the measured box. Do not force a minimum width — that stretches
        # a tight signature into a large rectangle.
        width_norm = _clamp(float(width_norm), 0.02, 0.95)
        height_norm = _clamp(float(height_norm if height_norm is not None else 0.04), 0.01, 0.95)
        stamp_png = normalize_signature_png(sig_png_bytes)
    else:
        width_norm = _clamp(float(width_norm), WIDTH_NORM_MIN, WIDTH_NORM_MAX)
        stamp_png = compose_adobe_stamp_png(sig_png_bytes, name, signed_at)
        with Image.open(io.BytesIO(stamp_png)) as im:
            sw, sh = im.size
        if sw < 1 or sh < 1:
            raise ValueError('Could not build signature stamp')
        aspect = sh / float(sw)

    doc = fitz.open(stream=pdf_bytes, filetype='pdf')
    try:
        if page_index < 0 or page_index >= doc.page_count:
            raise ValueError('Page out of range')
        page = doc[page_index]
        pw, ph = page.rect.width, page.rect.height
        if pw <= 0 or ph <= 0:
            raise ValueError('Invalid PDF page size')

        stamp_w = pw * width_norm
        if use_exact_rect:
            stamp_h = ph * float(height_norm)
        else:
            stamp_h = stamp_w * aspect

        x0 = pw * x_norm
        y0 = ph * y_norm

        # Prefer preserving the chosen top-left; only nudge if the stamp would
        # start off-page. Avoid sliding the stamp when it merely overflows.
        if x0 < 0:
            x0 = 0
        if y0 < 0:
            y0 = 0
        if use_exact_rect:
            if stamp_w > pw:
                stamp_h *= pw / stamp_w
                stamp_w = pw
                x0 = 0
            if stamp_h > ph:
                stamp_w *= ph / stamp_h
                stamp_h = ph
                y0 = 0
            if x0 + stamp_w > pw and stamp_w > 0:
                scale = max(0.01, (pw - x0) / stamp_w)
                stamp_w *= scale
                stamp_h *= scale
            if y0 + stamp_h > ph and stamp_h > 0:
                scale = max(0.01, (ph - y0) / stamp_h)
                stamp_w *= scale
                stamp_h *= scale
        else:
            if stamp_w > pw:
                stamp_w = pw
                x0 = 0
            if stamp_h > ph:
                stamp_h = ph
                y0 = 0
            if x0 + stamp_w > pw:
                x0 = max(0, pw - stamp_w)
            if y0 + stamp_h > ph:
                y0 = max(0, ph - stamp_h)

        rect = fitz.Rect(x0, y0, x0 + stamp_w, y0 + stamp_h)
        page.insert_image(rect, stream=stamp_png, keep_proportion=False)
        return doc.tobytes(deflate=True, garbage=4)
    finally:
        doc.close()

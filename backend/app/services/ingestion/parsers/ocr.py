"""OCR for pages that have no text layer.

Three things decide whether a scan is readable, and all three matter more than the
choice of engine:

1. **Resolution.** A scan is rendered at 300 dpi before recognition. At 200 dpi the
   engine joins words ("4during") and drops letters ("found" becomes "ound").
2. **Segmentation.** ``--psm 6`` tells Tesseract the page is a single uniform block
   of text, which is what a business document page is. The default auto
   segmentation guesses at columns and headings and loses the line structure.
3. **Pre-processing.** Converting to greyscale and stretching the contrast removes
   the grey noise a scan carries.

After recognition a conservative repair pass fixes whitespace artefacts only -
a digit glued to a following word, a missing space after a full stop. It never
changes letters or words, because the stored text is what a citation will quote:
inventing characters here would manufacture the evidence the whole platform
promises to verify.
"""

from __future__ import annotations

import io
import re
import shutil

from app.core.logging import get_logger

logger = get_logger(__name__)

DEFAULT_LANGUAGES = "eng"
#: Below this many characters a page is treated as having no usable text layer.
MIN_TEXT_CHARS = 40
OCR_DPI = 300
OCR_CONFIG = "--oem 1 --psm 6"

_DIGIT_THEN_WORD = re.compile(r"(?<=\d)(?=[A-Za-z]{2,})")
_TERMINAL_THEN_WORD = re.compile(r"(?<=[.,;:])(?=[A-Za-z]{2,})")


class OcrEngineUnavailable(Exception):
    """No Tesseract binary on this host."""


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def available_languages() -> set[str]:
    if not ocr_available():
        return set()
    import subprocess

    binary = shutil.which("tesseract")
    if binary is None:  # pragma: no cover - guarded by ocr_available()
        return set()
    try:
        output = subprocess.run(  # noqa: S603 - fixed arguments, no user input
            [binary, "--list-langs"], capture_output=True, text=True, timeout=10
        ).stdout
    except Exception:  # pragma: no cover - defensive
        return set()
    lines = [line.strip() for line in output.splitlines()[1:] if line.strip()]
    return set(lines)


def resolve_languages(requested: str) -> str:
    """Use the requested languages, dropping any whose pack is not installed.

    A missing language pack would otherwise make every scan fail, so the engine
    falls back to English and says so in the log rather than failing silently.
    """
    installed = available_languages()
    wanted = [part for part in requested.split("+") if part]
    usable = [part for part in wanted if part in installed]
    if usable == wanted:
        return requested
    if usable:
        logger.warning("ocr_languages_partial", requested=requested, using="+".join(usable))
        return "+".join(usable)
    logger.warning("ocr_languages_unavailable", requested=requested, using=DEFAULT_LANGUAGES)
    return DEFAULT_LANGUAGES


def repair_text(text: str) -> str:
    """Fix whitespace artefacts from recognition without altering words."""
    repaired = _DIGIT_THEN_WORD.sub(" ", text)
    repaired = _TERMINAL_THEN_WORD.sub(" ", repaired)
    # Normalise the runs of spaces and blank lines a scan produces.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in repaired.splitlines()]
    collapsed: list[str] = []
    for line in lines:
        if line or (collapsed and collapsed[-1]):
            collapsed.append(line)
    return "\n".join(collapsed).strip()


def recognise(page: object, *, languages: str = DEFAULT_LANGUAGES) -> str:
    """OCR one PyMuPDF page and return repaired text."""
    if not ocr_available():
        raise OcrEngineUnavailable("tesseract is not installed")

    import pytesseract
    from PIL import Image, ImageOps

    pixmap = page.get_pixmap(dpi=OCR_DPI)  # type: ignore[attr-defined]
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    prepared = ImageOps.autocontrast(image.convert("L"))
    raw = pytesseract.image_to_string(
        prepared, lang=resolve_languages(languages), config=OCR_CONFIG
    )
    return repair_text(raw)

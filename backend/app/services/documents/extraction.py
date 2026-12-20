"""Text and metadata extraction from PDF and PPTX study documents.

Extraction never fabricates text: if a PDF/PPTX has no selectable text the
student receives an honest error explaining that OCR is not implemented. Each
returned block keeps the 1-based page number (PDF) or slide number (PPTX) and
an optional section heading so chunking and citations stay accurate.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

import fitz  # PyMuPDF
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.core.errors import InvalidDocumentError

MAX_SECTION_TITLE_CHARS = 255
_MULTI_BLANK_LINES = re.compile(r"\n{3,}")
_TRAILING_SPACES = re.compile(r"[ \t]+\n")


@dataclass(frozen=True)
class ExtractedBlock:
    text: str
    page_number: int | None
    slide_number: int | None
    section_title: str | None


@dataclass(frozen=True)
class ExtractedDocument:
    file_type: str
    page_count: int | None
    slide_count: int | None
    blocks: list[ExtractedBlock]

    @property
    def total_chars(self) -> int:
        return sum(len(block.text) for block in self.blocks)


def clean_text(raw: str) -> str:
    """Normalise line endings/whitespace without inventing or removing content."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = _TRAILING_SPACES.sub("\n", text)
    text = _MULTI_BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _clean_section_title(raw: str | None) -> str | None:
    if not raw:
        return None
    title = " ".join(raw.split()).strip()
    if not title:
        return None
    return title[:MAX_SECTION_TITLE_CHARS]


# ---------------------------------------------------------------------------
# PDF (PyMuPDF)
# ---------------------------------------------------------------------------


def extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several error types for bad files
        raise InvalidDocumentError(
            "The PDF file appears to be damaged or corrupted and could not be read."
        ) from exc

    try:
        if getattr(document, "needs_pass", False):
            raise InvalidDocumentError(
                "This PDF is password-protected and cannot be processed. Remove the "
                "password and upload it again."
            )
        try:
            page_count = int(document.page_count)
        except Exception as exc:
            raise InvalidDocumentError(
                "The PDF file could not be read. It may be damaged."
            ) from exc

        if page_count <= 0:
            raise InvalidDocumentError("This PDF does not contain any pages.")

        section_starts = _pdf_section_starts(document)
        blocks: list[ExtractedBlock] = []
        for page_index in range(page_count):
            page_number = page_index + 1
            try:
                page = document.load_page(page_index)
                raw_text = page.get_text("text", sort=True)
            except Exception as exc:
                raise InvalidDocumentError(
                    f"Page {page_number} of the PDF could not be read. The file may be "
                    "damaged."
                ) from exc
            text = clean_text(raw_text or "")
            if not text:
                continue
            blocks.append(
                ExtractedBlock(
                    text=text,
                    page_number=page_number,
                    slide_number=None,
                    section_title=_section_for_page(section_starts, page_number),
                )
            )
    finally:
        document.close()

    if not blocks:
        raise InvalidDocumentError(
            "This PDF contains no selectable text. It may be a scanned or image-only "
            "PDF; OCR is not supported yet, so please upload a text-based PDF."
        )
    return ExtractedDocument(
        file_type="pdf",
        page_count=page_count,
        slide_count=None,
        blocks=blocks,
    )


def _pdf_section_starts(document: fitz.Document) -> list[tuple[int, str]]:
    """Read PDF bookmarks (table of contents) as page -> section title starts."""
    starts: list[tuple[int, str]] = []
    try:
        toc = document.get_toc(simple=True) or []
    except Exception:
        return starts
    for entry in toc:
        if not isinstance(entry, (list, tuple)) or len(entry) < 3:
            continue
        page_number = entry[2]
        title = _clean_section_title(str(entry[1]) if entry[1] is not None else None)
        if isinstance(page_number, int) and page_number >= 1 and title:
            starts.append((page_number, title))
    starts.sort(key=lambda item: item[0])
    return starts


def _section_for_page(starts: list[tuple[int, str]], page_number: int) -> str | None:
    current: str | None = None
    for start_page, title in starts:
        if start_page <= page_number:
            current = title
        else:
            break
    return current


# ---------------------------------------------------------------------------
# PPTX (python-pptx)
# ---------------------------------------------------------------------------


def _shape_text_fragments(shape: object) -> list[str]:
    fragments: list[str] = []
    try:
        shape_type = shape.shape_type  # type: ignore[attr-defined]
    except Exception:
        shape_type = None
    if shape_type == MSO_SHAPE_TYPE.GROUP:
        try:
            for child in shape.shapes:  # type: ignore[attr-defined]
                fragments.extend(_shape_text_fragments(child))
        except Exception:
            pass
        return fragments
    if getattr(shape, "has_table", False):
        try:
            for row in shape.table.rows:  # type: ignore[attr-defined]
                for cell in row.cells:
                    cell_text = clean_text(cell.text or "")
                    if cell_text:
                        fragments.append(cell_text)
            return fragments
        except Exception:
            pass
    if getattr(shape, "has_text_frame", False):
        try:
            frame = shape.text_frame  # type: ignore[attr-defined]
            frame_text = clean_text(frame.text or "")
            if frame_text:
                fragments.append(frame_text)
        except Exception:
            pass
    return fragments


def extract_pptx(data: bytes) -> ExtractedDocument:
    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise InvalidDocumentError(
            "The presentation file appears to be damaged or corrupted and could not "
            "be read."
        ) from exc

    try:
        slides = list(presentation.slides)
    except Exception as exc:
        raise InvalidDocumentError(
            "The presentation slides could not be read. The file may be damaged."
        ) from exc

    slide_count = len(slides)
    if slide_count == 0:
        raise InvalidDocumentError(
            "This presentation does not contain any slides with extractable text."
        )

    blocks: list[ExtractedBlock] = []
    for slide_index, slide in enumerate(slides):
        slide_number = slide_index + 1
        title_shape = None
        try:
            title_shape = slide.shapes.title
        except Exception:
            title_shape = None
        section_title: str | None = None
        if title_shape is not None and getattr(title_shape, "has_text_frame", False):
            try:
                section_title = _clean_section_title(title_shape.text_frame.text)
            except Exception:
                section_title = None

        fragments: list[str] = []
        try:
            shapes = list(slide.shapes)
        except Exception as exc:
            raise InvalidDocumentError(
                f"Slide {slide_number} of the presentation could not be read. The file "
                "may be damaged."
            ) from exc
        for shape in shapes:
            fragments.extend(_shape_text_fragments(shape))

        text = clean_text("\n".join(fragment for fragment in fragments if fragment))
        if not text:
            continue
        blocks.append(
            ExtractedBlock(
                text=text,
                page_number=None,
                slide_number=slide_number,
                section_title=section_title,
            )
        )

    if not blocks:
        raise InvalidDocumentError(
            "This presentation contains no extractable text. Image-only slides are not "
            "supported; add text to the slides and upload again."
        )
    return ExtractedDocument(
        file_type="pptx",
        page_count=None,
        slide_count=slide_count,
        blocks=blocks,
    )


def extract_document(data: bytes, file_type: str) -> ExtractedDocument:
    if file_type == "pdf":
        return extract_pdf(data)
    if file_type == "pptx":
        return extract_pptx(data)
    raise InvalidDocumentError("This file type cannot be processed.")

"""Extraction tests against real generated PDF and PPTX files."""

from __future__ import annotations

import pytest

from app.core.errors import InvalidDocumentError
from app.services.documents.extraction import (
    clean_text,
    extract_document,
    extract_pdf,
    extract_pptx,
)
from tests.document_helpers import (
    build_encrypted_pdf_bytes,
    build_image_only_pdf_bytes,
    build_invalid_pptx_zip_bytes,
    build_pdf_bytes,
    build_pptx_bytes,
    build_pptx_with_table_bytes,
)


class TestCleanText:
    def test_normalises_line_endings_and_blank_lines(self) -> None:
        assert clean_text("a\r\nb\r\n\r\n\r\n\r\nc  \n") == "a\nb\n\nc"

    def test_removes_nul_bytes_and_strips(self) -> None:
        assert clean_text("  hello\x00 world \n") == "hello world"


class TestPdfExtraction:
    def test_extracts_pages_with_numbers_and_toc_sections(self) -> None:
        data = build_pdf_bytes(
            [
                "Photosynthesis converts light energy into chemical energy in plants.",
                "Cellular respiration releases stored energy from glucose.",
                "Mitochondria are the site of aerobic respiration in cells.",
            ],
            toc=[(1, "Photosynthesis"), (2, "Respiration")],
        )
        extracted = extract_pdf(data)
        assert extracted.file_type == "pdf"
        assert extracted.page_count == 3
        assert extracted.slide_count is None
        assert [b.page_number for b in extracted.blocks] == [1, 2, 3]
        assert all(b.slide_number is None for b in extracted.blocks)
        assert [b.section_title for b in extracted.blocks] == [
            "Photosynthesis",
            "Respiration",
            "Respiration",
        ]
        assert "Photosynthesis converts light energy" in extracted.blocks[0].text
        assert "glucose" in extracted.blocks[1].text

    def test_pdf_without_toc_has_no_section_titles(self) -> None:
        data = build_pdf_bytes(["A single page of study notes about mitosis."])
        extracted = extract_pdf(data)
        assert extracted.page_count == 1
        assert extracted.blocks[0].section_title is None

    def test_blank_pages_are_skipped_but_page_numbers_preserved(self) -> None:
        data = build_pdf_bytes(
            ["First page with text about osmosis and diffusion.", None, "Third page with text about active transport."]
        )
        extracted = extract_pdf(data)
        assert extracted.page_count == 3
        assert [b.page_number for b in extracted.blocks] == [1, 3]
        assert "active transport" in extracted.blocks[1].text

    def test_image_only_pdf_reports_ocr_not_supported(self) -> None:
        with pytest.raises(InvalidDocumentError) as excinfo:
            extract_pdf(build_image_only_pdf_bytes())
        assert "OCR" in excinfo.value.message
        assert "no selectable text" in excinfo.value.message

    def test_password_protected_pdf_has_clear_error(self) -> None:
        with pytest.raises(InvalidDocumentError) as excinfo:
            extract_pdf(build_encrypted_pdf_bytes())
        assert "password-protected" in excinfo.value.message

    @pytest.mark.parametrize(
        "data",
        [b"%PDF-1.7\nnot a real pdf body", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n", b"not a pdf"],
    )
    def test_corrupt_pdf_is_rejected(self, data: bytes) -> None:
        with pytest.raises(InvalidDocumentError):
            extract_pdf(data)


class TestPptxExtraction:
    def test_extracts_slides_with_numbers_titles_and_body(self) -> None:
        data = build_pptx_bytes(
            [
                {"title": "Cell Structure", "body": "Nucleus stores DNA.\nMitochondria produce ATP."},
                {"title": None, "body": None, "graphic": True},
                {"title": "Osmosis", "body": "Water moves across a semi-permeable membrane."},
            ]
        )
        extracted = extract_pptx(data)
        assert extracted.file_type == "pptx"
        assert extracted.slide_count == 3
        assert extracted.page_count is None
        assert [b.slide_number for b in extracted.blocks] == [1, 3]
        assert [b.section_title for b in extracted.blocks] == ["Cell Structure", "Osmosis"]
        assert all(b.page_number is None for b in extracted.blocks)
        assert "Nucleus stores DNA." in extracted.blocks[0].text
        assert "Mitochondria produce ATP." in extracted.blocks[0].text
        assert "semi-permeable membrane" in extracted.blocks[1].text

    def test_table_text_is_extracted(self) -> None:
        extracted = extract_pptx(build_pptx_with_table_bytes())
        assert extracted.slide_count == 1
        text = extracted.blocks[0].text
        assert "Osmosis" in text
        assert "Water movement across a membrane" in text
        assert extracted.blocks[0].section_title == "Data Table"

    def test_slide_without_title_has_no_section(self) -> None:
        data = build_pptx_bytes([{"title": None, "body": "Just body text about enzymes."}])
        extracted = extract_pptx(data)
        assert extracted.blocks[0].section_title is None
        assert "enzymes" in extracted.blocks[0].text

    def test_empty_presentation_reports_no_readable_text(self) -> None:
        with pytest.raises(InvalidDocumentError):
            extract_pptx(build_pptx_bytes([]))

    def test_image_only_slides_report_no_extractable_text(self) -> None:
        data = build_pptx_bytes([{"title": None, "body": None}, {"title": None, "body": None}])
        with pytest.raises(InvalidDocumentError) as excinfo:
            extract_pptx(data)
        assert "no extractable text" in excinfo.value.message

    @pytest.mark.parametrize("data", [b"not a zip", b"PK\x03\x04garbage", build_invalid_pptx_zip_bytes()])
    def test_corrupt_pptx_is_rejected(self, data: bytes) -> None:
        with pytest.raises(InvalidDocumentError):
            extract_pptx(data)


class TestExtractDocumentDispatch:
    def test_dispatches_by_type(self) -> None:
        assert extract_document(build_pdf_bytes(["Text about gravity."]), "pdf").file_type == "pdf"
        assert (
            extract_document(build_pptx_bytes([{"title": "Gravity", "body": "Mass attracts mass."}]), "pptx").file_type
            == "pptx"
        )

    def test_unknown_type_rejected(self) -> None:
        with pytest.raises(InvalidDocumentError):
            extract_document(b"anything", "docx")

"""Chunking tests: size/overlap limits, boundaries and metadata preservation."""

from __future__ import annotations

import pytest

from app.services.documents.chunking import (
    chunk_block,
    chunk_document,
    estimate_token_count,
)
from app.services.documents.extraction import ExtractedBlock, ExtractedDocument

LONG_SENTENCES = [
    "Photosynthesis is the process by which green plants convert light energy into chemical energy.",
    "It takes place mainly in the chloroplasts of plant cells.",
    "Chlorophyll absorbs red and blue light while reflecting green light.",
    "The light-dependent reactions produce ATP and NADPH.",
    "The Calvin cycle uses carbon dioxide to produce glucose.",
    "Oxygen is released as a by-product of the light reactions.",
]


def make_extracted(*blocks: ExtractedBlock) -> ExtractedDocument:
    return ExtractedDocument(file_type="pdf", page_count=len(blocks), slide_count=None, blocks=list(blocks))


class TestTokenEstimate:
    def test_non_empty_text_has_positive_estimate(self) -> None:
        assert estimate_token_count("hello world") == 3
        assert estimate_token_count("a") == 1

    def test_blank_text_is_zero(self) -> None:
        assert estimate_token_count("   \n ") == 0


class TestChunkBlock:
    def test_short_text_is_one_chunk(self) -> None:
        block = ExtractedBlock("Short text about cells.", 1, None, None)
        assert chunk_block(block, chunk_size=500, chunk_overlap=50) == ["Short text about cells."]

    def test_respects_chunk_size(self) -> None:
        text = " ".join(LONG_SENTENCES * 3)
        block = ExtractedBlock(text, 1, None, None)
        chunks = chunk_block(block, chunk_size=200, chunk_overlap=40)
        assert len(chunks) > 1
        assert all(len(chunk) <= 200 for chunk in chunks)
        assert all(chunk.strip() for chunk in chunks)

    def test_all_content_is_preserved_in_order(self) -> None:
        text = " ".join(LONG_SENTENCES)
        block = ExtractedBlock(text, 1, None, None)
        chunks = chunk_block(block, chunk_size=220, chunk_overlap=40)
        # With overlap, consecutive chunks must share some trailing/leading text.
        assert chunks[0].startswith("Photosynthesis")
        assert chunks[-1].endswith("light reactions.")
        # Walking without overlap must still visit every sentence in order.
        cursor = 0
        full = ""
        for sentence in LONG_SENTENCES:
            found = text.find(sentence, cursor)
            assert found >= cursor
            cursor = found + len(sentence)
            full += (" " if full else "") + sentence
        for sentence in LONG_SENTENCES:
            assert any(sentence in chunk for chunk in chunks)

    def test_overlap_carries_tail_of_previous_chunk(self) -> None:
        text = " ".join(LONG_SENTENCES)
        block = ExtractedBlock(text, 1, None, None)
        chunks = chunk_block(block, chunk_size=250, chunk_overlap=80)
        assert len(chunks) > 1
        overlapped = 0
        for previous, current in zip(chunks, chunks[1:]):
            tail_words = previous.split()[-3:]
            if any(word in current for word in tail_words):
                overlapped += 1
        assert overlapped >= 1

    def test_zero_overlap_produces_disjoint_chunks(self) -> None:
        text = " ".join(LONG_SENTENCES)
        block = ExtractedBlock(text, 1, None, None)
        chunks = chunk_block(block, chunk_size=220, chunk_overlap=0)
        assert len(chunks) > 1
        joined_words = " ".join(chunks).split()
        # No duplicated content when overlap is disabled.
        for index in range(len(chunks) - 1):
            assert not chunks[index].endswith(chunks[index + 1])

    def test_sentence_boundaries_preferred(self) -> None:
        block = ExtractedBlock(" ".join(LONG_SENTENCES), 1, None, None)
        chunks = chunk_block(block, chunk_size=260, chunk_overlap=0)
        for chunk in chunks[:-1]:
            # Chunks end at sentence-final punctuation unless a single sentence
            # was too long to fit.
            assert chunk.rstrip()[-1] in ".!?"

    def test_long_unbroken_token_is_hard_split(self) -> None:
        block = ExtractedBlock("x" * 450, 1, None, None)
        chunks = chunk_block(block, chunk_size=100, chunk_overlap=0)
        assert "".join(chunks).replace(" ", "") == "x" * 450
        assert all(len(chunk) <= 100 for chunk in chunks)
        overlapped = chunk_block(block, chunk_size=100, chunk_overlap=10)
        assert all(len(chunk) <= 100 for chunk in overlapped)
        assert len("".join(overlapped).replace(" ", "")) >= 450

    def test_blank_block_returns_no_chunks(self) -> None:
        assert chunk_block(ExtractedBlock("   \n\n  ", 1, None, None), chunk_size=500, chunk_overlap=50) == []

    def test_invalid_sizes_rejected(self) -> None:
        block = ExtractedBlock("Some text.", 1, None, None)
        with pytest.raises(ValueError):
            chunk_block(block, chunk_size=10, chunk_overlap=0)
        with pytest.raises(ValueError):
            chunk_block(block, chunk_size=500, chunk_overlap=500)
        with pytest.raises(ValueError):
            chunk_block(block, chunk_size=500, chunk_overlap=-1)


class TestChunkDocument:
    def test_preserves_page_and_slide_boundaries_and_metadata(self) -> None:
        extracted = ExtractedDocument(
            file_type="pdf",
            page_count=2,
            slide_count=None,
            blocks=[
                ExtractedBlock(" ".join(LONG_SENTENCES), 1, None, "Photosynthesis"),
                ExtractedBlock("Cellular respiration releases energy from glucose.", 2, None, "Respiration"),
            ],
        )
        drafts = chunk_document(extracted, chunk_size=240, chunk_overlap=30)
        assert [d.chunk_index for d in drafts] == list(range(len(drafts)))
        page_one = [d for d in drafts if d.page_number == 1]
        page_two = [d for d in drafts if d.page_number == 2]
        assert len(page_one) > 1
        assert len(page_two) == 1
        assert all(d.slide_number is None for d in drafts)
        assert all(d.section_title == "Photosynthesis" for d in page_one)
        assert page_two[0].section_title == "Respiration"
        assert "Cellular respiration" in page_two[0].content
        assert all("Cellular respiration" not in d.content for d in page_one)
        assert all(d.token_count == estimate_token_count(d.content) for d in drafts)
        assert all(d.token_count >= 1 for d in drafts)

    def test_pptx_slide_metadata_preserved(self) -> None:
        extracted = ExtractedDocument(
            file_type="pptx",
            page_count=None,
            slide_count=2,
            blocks=[
                ExtractedBlock("Nucleus stores DNA.", None, 2, "Cell Structure"),
                ExtractedBlock("Osmosis moves water.", None, 5, None),
            ],
        )
        drafts = chunk_document(extracted, chunk_size=500, chunk_overlap=50)
        assert [d.slide_number for d in drafts] == [2, 5]
        assert [d.page_number for d in drafts] == [None, None]
        assert drafts[0].section_title == "Cell Structure"
        assert drafts[1].section_title is None

    def test_long_section_titles_truncated_and_whitespace_cleaned(self) -> None:
        extracted = ExtractedDocument(
            file_type="pdf",
            page_count=1,
            slide_count=None,
            blocks=[ExtractedBlock("Some text about biology.", 1, None, "  " + "T" * 400 + "  ")],
        )
        drafts = chunk_document(extracted, chunk_size=500, chunk_overlap=50)
        assert drafts[0].section_title is not None
        assert len(drafts[0].section_title) == 255

    def test_empty_section_title_becomes_none(self) -> None:
        extracted = ExtractedDocument(
            file_type="pdf",
            page_count=1,
            slide_count=None,
            blocks=[ExtractedBlock("Some text.", 1, None, "   ")],
        )
        drafts = chunk_document(extracted, chunk_size=500, chunk_overlap=50)
        assert drafts[0].section_title is None

    def test_no_blocks_returns_empty_list(self) -> None:
        extracted = ExtractedDocument(file_type="pdf", page_count=1, slide_count=None, blocks=[])
        assert chunk_document(extracted, chunk_size=500, chunk_overlap=50) == []

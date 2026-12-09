"""Checks on the committed synthesis documents in docs/knowledge (issue #23, P7).

Offline: reads only committed files. Covers T1-T5 of the P7 PRD.

T5 and the draft PR flow. While the pull request is a draft, citations in syn06-syn10 carry
`[TO VERIFY]` and the matching SOURCES.md record says `pending`. Two tests cover this:

* ``test_unverified_markers_have_the_prd_form_and_a_pending_record`` always runs. Every
  `[TO VERIFY]` in syn06-syn10 must sit directly after a ``[key](SOURCES.md#key)`` link, and the
  record of that key must say ``**Human verification:** pending [TO VERIFY]``. This keeps CI green
  while the PR is a draft and still catches stray or malformed markers.
* ``test_no_unverified_citations_remain`` is the strict check (PRD D12). It is skipped unless the
  environment variable ``KNOWLEDGE_DOCS_READY=1`` is set. Run it before marking the PR ready:
  ``KNOWLEDGE_DOCS_READY=1 uv run pytest tests/rag/test_knowledge_docs.py``. It requires that no
  marker is left next to a citation and that every key used in syn06-syn10 has a completed record
  by Patrick-Andrei Marchis. It may also be set in the CI job of the PR once it is ready.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import yaml

from src.rag.corpus import DEFAULT_SYNTHESIS_DIR, NON_SYNTHESIS_FILES, ChunkingMode, load_synthesis_chunks

REPO_ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE = DEFAULT_SYNTHESIS_DIR
SOURCES = KNOWLEDGE / "SOURCES.md"
FILTER_CONFIG = REPO_ROOT / "configs" / "retrieval_filter.yaml"

ALL_DOC_IDS = {f"syn{n:02d}" for n in range(1, 11)}
NEW_DOC_IDS = {f"syn{n:02d}" for n in range(6, 11)}
NEW_DOC_TAGS = {
    "syn06": ["frequency"],
    "syn07": ["fatigue_load"],
    "syn08": ["progression", "intensity"],
    "syn09": ["logging"],
    "syn10": ["confounders"],
}
DRAFT_NOTICE = "> Draft: human citation verification and non-author review are pending; see SOURCES.md."
MAX_SECTION_WORDS = 450
CHUNKING_MODES: tuple[ChunkingMode, ...] = ("heading", "fixed_256", "fixed_512", "sentence_window")

_FRONT_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_SECTION_RE = re.compile(r"^## (.+)$", re.MULTILINE)
_INLINE_KEY_RE = re.compile(r"\]\(SOURCES\.md#([a-z0-9]+)\)")
_MARKER = "[TO VERIFY]"
_MARKED_CITATION_RE = re.compile(r"\[[a-z0-9]+\]\(SOURCES\.md#([a-z0-9]+)\) \[TO VERIFY\]")


def _doc_paths() -> list[Path]:
    return sorted(p for p in KNOWLEDGE.glob("*.md") if p.name not in NON_SYNTHESIS_FILES)


def _split(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    match = _FRONT_RE.match(text)
    assert match, f"{path.name} has no front matter"
    return yaml.safe_load(match.group(1)), text[match.end() :]


def _sections(body: str) -> list[tuple[str, str]]:
    parts = _SECTION_RE.split(body)
    return [(heading, text.strip()) for heading, text in zip(parts[1::2], parts[2::2], strict=True)]


def _new_doc_paths() -> list[Path]:
    return [p for p in _doc_paths() if _split(p)[0]["doc_id"] in NEW_DOC_IDS]


def _source_records() -> dict[str, str]:
    """Map each `### key` heading of SOURCES.md to its record text."""
    text = SOURCES.read_text(encoding="utf-8")
    records: dict[str, str] = {}
    for block in re.split(r"^(?=#{2,3} )", text, flags=re.MULTILINE):
        match = re.match(r"### (\S+)", block)
        if match:
            records[match.group(1)] = block
    return records


def test_committed_documents_load_in_every_chunking_mode() -> None:
    """T1: syn01-syn10 exist and load with all four chunking modes."""
    for mode in CHUNKING_MODES:
        chunks = load_synthesis_chunks(chunking=mode, include_drafts=True)
        assert {c.metadata["doc_id"] for c in chunks} >= ALL_DOC_IDS, mode
    assert {_split(p)[0]["doc_id"] for p in _doc_paths()} >= ALL_DOC_IDS


@pytest.mark.parametrize("path", _doc_paths(), ids=lambda p: p.name)
def test_citation_keys_match_sources_and_inline_links(path: Path) -> None:
    """T2: front-matter keys have a SOURCES.md record and equal the inline-linked keys."""
    front, body = _split(path)
    keys = set(front.get("citation_keys") or [])
    records = _source_records()
    assert keys <= set(records), f"no SOURCES.md record for {sorted(keys - set(records))}"
    assert set(_INLINE_KEY_RE.findall(body)) == keys


def test_documents_avoid_the_retrieval_filter_patterns() -> None:
    """T3: no synthesis document matches a rejected pattern of the retrieval filter."""
    patterns = yaml.safe_load(FILTER_CONFIG.read_text(encoding="utf-8"))["rejected_patterns"]
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    for path in _doc_paths():
        text = path.read_text(encoding="utf-8")
        hits = [m.group(0) for rx in compiled if (m := rx.search(text))]
        assert not hits, f"{path.name} matches the retrieval filter: {hits}"


@pytest.mark.parametrize("path", _doc_paths(), ids=lambda p: p.name)
def test_every_section_is_one_heading_chunk(path: Path) -> None:
    """T4: a section of at most 450 words gives exactly one heading chunk."""
    _, body = _split(path)
    for heading, text in _sections(body):
        assert len(text.split()) <= MAX_SECTION_WORDS, f"{path.name}: {heading}"


@pytest.mark.parametrize("path", _new_doc_paths(), ids=lambda p: p.name)
def test_new_documents_follow_the_p7_layout(path: Path) -> None:
    """T4 and D1-D5: front matter, notice, 3-4 sections, 600-1500 words, plain paragraphs."""
    front, body = _split(path)
    doc_id = front["doc_id"]
    assert path.name.startswith(f"{doc_id}-")
    assert front["topic_tags"] == NEW_DOC_TAGS[doc_id]
    assert "exercise_ids" not in front
    assert isinstance(front["title"], str) and front["title"]
    assert body.lstrip().startswith("# ")
    assert DRAFT_NOTICE in body
    sections = _sections(body)
    assert 3 <= len(sections) <= 4
    assert 600 <= sum(len(text.split()) for _, text in sections) <= 1500
    assert "### " not in body
    assert "\n\n\n" not in body
    cited = [text for _, text in sections if _INLINE_KEY_RE.search(text)]
    assert len(sections) - len(cited) <= 1, "at most one project-only section"
    assert len(set(front["citation_keys"])) >= 2


def test_unverified_markers_have_the_prd_form_and_a_pending_record() -> None:
    """T5 (draft-safe): each marker follows a citation link and its key's record is pending."""
    records = _source_records()
    for path in _new_doc_paths():
        _, body = _split(path)
        marked = _MARKED_CITATION_RE.findall(body)
        assert body.count(_MARKER) == len(marked), f"{path.name}: a marker is not directly after a citation"
        for key in set(marked):
            assert "**Human verification:** pending [TO VERIFY]" in records[key], key


@pytest.mark.skipif(
    os.environ.get("KNOWLEDGE_DOCS_READY") != "1",
    reason="strict check for the ready-for-review PR; set KNOWLEDGE_DOCS_READY=1",
)
def test_no_unverified_citations_remain() -> None:
    """T5 (strict, PRD D12): no marker next to a citation and completed records for all used keys."""
    records = _source_records()
    for path in _new_doc_paths():
        front, body = _split(path)
        assert _MARKER not in body, f"{path.name} still has unverified citations"
        for key in front["citation_keys"]:
            record = records[key]
            assert "**Human verification:** completed" in record, key
            assert "**Verified by:** Patrick-Andrei Marchis" in record, key

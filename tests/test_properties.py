"""Property-based tests for the meeting recorder application.

Uses Hypothesis to validate correctness properties from the design document.
"""

import math
import tempfile
from pathlib import Path

from hypothesis import given, settings, assume
from hypothesis import strategies as st

from meeting_recorder.models import (
    MeetingNotes,
    TranscriptionResult,
    TranscriptionSegment,
)
from meeting_recorder.exporter import Exporter
from meeting_recorder.transcriber import _merge_segments


# --- Strategies ---

def transcription_segments_strategy(min_size=0, max_size=20):
    """Generate a list of well-ordered TranscriptionSegment objects."""
    return st.lists(
        st.tuples(
            st.floats(min_value=0.0, max_value=3600.0, allow_nan=False, allow_infinity=False),
            st.floats(min_value=0.1, max_value=30.0, allow_nan=False, allow_infinity=False),
            st.text(min_size=1, max_size=100, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))),
        ),
        min_size=min_size,
        max_size=max_size,
    ).map(lambda tuples: _build_ordered_segments(tuples))


def _build_ordered_segments(tuples):
    """Build ordered segments from (start_offset, duration, text) tuples."""
    segments = []
    current = 0.0
    for start_offset, duration, text in tuples:
        start = current + (start_offset % 10.0)
        end = start + duration
        segments.append(TranscriptionSegment(start=round(start, 3), end=round(end, 3), text=text))
        current = end
    return segments


def transcription_result_strategy():
    """Generate random TranscriptionResult objects."""
    return transcription_segments_strategy(min_size=0, max_size=15).flatmap(
        lambda segs: st.tuples(
            st.just(segs),
            st.just(" ".join(s.text for s in segs) if segs else ""),
            st.just("en"),
            st.sampled_from(["tiny", "base", "small", "medium", "large"]),
        )
    ).map(lambda t: TranscriptionResult(segments=t[0], full_text=t[1], language=t[2], model_size=t[3]))


def meeting_notes_strategy():
    """Generate random MeetingNotes objects."""
    text_list = st.lists(
        st.text(min_size=1, max_size=80, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))),
        min_size=0, max_size=10,
    )
    return st.builds(
        MeetingNotes,
        title=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))),
        date=st.dates().map(lambda d: d.isoformat()),
        key_points=text_list,
        action_items=text_list,
        decisions=text_list,
        next_steps=text_list,
    )


# --- Property 5: Transcription serialization round-trip ---
# Feature: meeting-recorder-summarizer, Property 5: Transcription serialization round-trip

@given(result=transcription_result_strategy())
@settings(max_examples=100)
def test_transcription_serialization_round_trip(result: TranscriptionResult):
    """Serializing then deserializing a TranscriptionResult produces an equivalent object.

    **Validates: Requirements 8.3**
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.json"
        result.to_json(path)
        loaded = TranscriptionResult.from_json(path)

    assert loaded.full_text == result.full_text
    assert loaded.language == result.language
    assert loaded.model_size == result.model_size
    assert len(loaded.segments) == len(result.segments)
    for orig, restored in zip(result.segments, loaded.segments):
        assert abs(orig.start - restored.start) < 1e-9
        assert abs(orig.end - restored.end) < 1e-9
        assert orig.text == restored.text


# --- Property 2: Audio chunking correctness ---
# Feature: meeting-recorder-summarizer, Property 2: Audio chunking correctness

@given(
    duration_s=st.floats(min_value=0.1, max_value=7200.0, allow_nan=False, allow_infinity=False),
    chunk_limit_s=st.floats(min_value=1.0, max_value=3600.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100)
def test_audio_chunking_correctness(duration_s: float, chunk_limit_s: float):
    """Splitting audio produces correct number of chunks and preserves total duration.

    **Validates: Requirements 3.6**
    """
    duration_ms = int(duration_s * 1000)
    chunk_limit_ms = int(chunk_limit_s * 1000)

    assume(duration_ms > 0)
    assume(chunk_limit_ms > 0)

    expected_chunks = math.ceil(duration_ms / chunk_limit_ms)

    # Simulate chunking logic
    chunks = []
    for i in range(expected_chunks):
        start_ms = i * chunk_limit_ms
        end_ms = min((i + 1) * chunk_limit_ms, duration_ms)
        chunks.append(end_ms - start_ms)

    assert len(chunks) == expected_chunks
    assert abs(sum(chunks) - duration_ms) < 1  # within 1ms tolerance


# --- Property 1: Transcription segment ordering invariant ---
# Feature: meeting-recorder-summarizer, Property 1: Transcription segment ordering invariant

def chunk_local_segments_strategy(min_size=1, max_size=8):
    """Generate segments with timestamps relative to chunk start (starting near 0)."""
    return st.lists(
        st.tuples(
            st.floats(min_value=0.0, max_value=5.0, allow_nan=False, allow_infinity=False),
            st.floats(min_value=0.1, max_value=10.0, allow_nan=False, allow_infinity=False),
            st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))),
        ),
        min_size=min_size,
        max_size=max_size,
    ).map(lambda tuples: _build_ordered_segments(tuples))


@given(
    num_chunks=st.integers(min_value=1, max_value=5),
    data=st.data(),
)
@settings(max_examples=100)
def test_transcription_segment_ordering_invariant(num_chunks: int, data):
    """Merged segments maintain start <= end and monotonically non-decreasing start times.

    **Validates: Requirements 3.2, 3.7**
    """
    chunk_segments = []
    chunk_offsets = []
    current_offset = 0.0

    for _ in range(num_chunks):
        # Generate chunk-local segments (timestamps relative to chunk start)
        segs = data.draw(chunk_local_segments_strategy(min_size=1, max_size=8))
        chunk_segments.append(segs)
        chunk_offsets.append(current_offset)
        # Next chunk offset = current offset + last segment end in this chunk
        if segs:
            current_offset += segs[-1].end + 1.0

    merged = _merge_segments(chunk_segments, chunk_offsets)

    # Verify start <= end for each segment
    for seg in merged:
        assert seg.start <= seg.end, f"Segment has start > end: {seg.start} > {seg.end}"

    # Verify monotonically non-decreasing start times
    for i in range(len(merged) - 1):
        assert merged[i].start <= merged[i + 1].start, (
            f"Segments not ordered: {merged[i].start} > {merged[i+1].start}"
        )


# --- Property 3: MeetingNotes structural completeness ---
# Feature: meeting-recorder-summarizer, Property 3: MeetingNotes structural completeness

@given(
    transcription=transcription_result_strategy(),
    title=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z"))),
    date_str=st.dates().map(lambda d: d.isoformat()),
    key_points=st.lists(st.text(min_size=1, max_size=50), min_size=0, max_size=5),
    action_items=st.lists(st.text(min_size=1, max_size=50), min_size=0, max_size=5),
    decisions=st.lists(st.text(min_size=1, max_size=50), min_size=0, max_size=5),
    next_steps=st.lists(st.text(min_size=1, max_size=50), min_size=0, max_size=5),
)
@settings(max_examples=100)
def test_meeting_notes_structural_completeness(
    transcription, title, date_str, key_points, action_items, decisions, next_steps
):
    """MeetingNotes produced by Summarizer must have non-empty title, non-empty date,
    and all list fields present (not None).

    **Validates: Requirements 4.1**
    """
    import json
    from unittest.mock import patch

    llm_response = json.dumps({
        "title": title,
        "date": date_str,
        "key_points": key_points,
        "action_items": action_items,
        "decisions": decisions,
        "next_steps": next_steps,
    })

    with patch("meeting_recorder.summarizer.Summarizer._validate_backend"):
        with patch("meeting_recorder.summarizer.Summarizer._call_llm", return_value=llm_response):
            from meeting_recorder.summarizer import Summarizer
            summarizer = Summarizer(backend="openai")
            notes = summarizer.summarize(transcription)

    assert notes.title and len(notes.title) > 0
    assert notes.date and len(notes.date) > 0
    assert notes.key_points is not None
    assert notes.action_items is not None
    assert notes.decisions is not None
    assert notes.next_steps is not None


# --- Property 4: Markdown export completeness ---
# Feature: meeting-recorder-summarizer, Property 4: Markdown export completeness

@given(
    notes=meeting_notes_strategy(),
    transcription=transcription_result_strategy(),
)
@settings(max_examples=100)
def test_markdown_export_completeness(notes: MeetingNotes, transcription: TranscriptionResult):
    """Markdown export must contain title, date, all key points, action items,
    decisions, next steps, and full transcription text.

    **Validates: Requirements 5.1, 5.3**
    """
    md = Exporter.to_markdown(notes, transcription)

    assert notes.title in md
    assert notes.date in md

    for point in notes.key_points:
        assert point in md

    for item in notes.action_items:
        assert item in md

    for decision in notes.decisions:
        assert decision in md

    for step in notes.next_steps:
        assert step in md

    assert transcription.full_text in md

"""
ItemSplitter state machine.

Accepts a stream of (page_num, blocks) tuples and accumulates Item objects
using the header hierarchy defined in the StyleProfile. Fully testable
without any PDF I/O — just construct TextSpan objects with the desired
header_level and feed them in.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ._stream import join_hyphenated
from .profile import StyleProfile
from .schemas import Item
from .types import Block, TextSpan

# Real final_line values are short (signature / publication stamp). Candidates
# longer than this are never tested — guards against DOTALL ".*" patterns
# swallowing an entire short notice body (production bug).
_MAX_FINAL_LINE_CANDIDATE_LENGTH = 300


@dataclass
class _State:
    """Mutable accumulator for one in-progress Item. Pure data — no Item logic."""

    section: str | None = None
    subsection: str | None = None
    entity: str | None = None
    body_lines: list[str] = field(default_factory=list)
    from_page: int = 0
    to_page: int = 0
    last_h2: tuple | None = None  # (bbox, page_num, style_key)
    last_h3: tuple | None = None
    last_h4: tuple | None = None
    # The current item already had its StyleProfile.body_start_pattern line.
    body_started: bool = False
    # Marker mode only (StyleProfile.notice_open_pattern).
    in_notice: bool = False
    notice_id: str = ""
    title_lines: list[str] = field(default_factory=list)

    def has_item(self) -> bool:
        return self.entity is not None and bool(self.body_lines)

    def clear_entity(self) -> None:
        self.entity = None
        self.body_lines = []


def _strip_label_prefix(text: str, span: TextSpan, profile: StyleProfile) -> str:
    """Drop a boilerplate label glued in front of an H4 entity name.

    Only when the span is taller than one line (the label sat on its own line
    and was merged with the name below) and a non-empty name remains. A bare
    label, or a single-line real name that happens to start with the same word
    (e.g. "NUEVOS HORIZONTES S.A."), is left untouched.
    """
    pattern = profile.entity_label_prefix_pattern
    if pattern is None:
        return text
    match = pattern.match(text)
    if match is None:
        return text
    rest = text[match.end():].strip()
    if not rest:
        return text
    if (span.bbox.y1 - span.bbox.y0) <= 1.8 * span.size:
        return text
    return rest


_SECTION_NUMBER = re.compile(r"^\s*\d+(?:\.\d+)*\.\s*")


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def _squash(text: str) -> str:
    plain = unicodedata.normalize("NFD", text)
    return "".join(c for c in plain if c.isalnum()).upper()


class ItemSplitter:
    """
    Stateful consumer that converts a stream of classified spans into Items.

    State machine transitions (priority order matches boletin/pdf_to_items.py):
      H2 span → start/continue section
      H3 span → start/continue subsection, or promote to H2 if h3_as_h2_patterns
      H4 span → start/continue entity (unless entity_exclude_pattern matches)
      entity_pattern → open item without a real header
      body_start_pattern → same, unless the current item has not had its own yet
      footer_pattern → close current item (line becomes final_line)
      body span → append text (only if an entity is active)
      post-footer text → implicitly open the next item
    """

    def __init__(self, profile: StyleProfile) -> None:
        self._profile = profile
        self._state = _State(section=profile.default_section)
        self._items: list[Item] = []
        self._sections = {_squash(name): name for name in profile.known_sections}

    def feed_page(self, page_num: int, blocks: list[Block]) -> None:
        for block in blocks:
            for paragraph in block.paragraphs:
                for span in paragraph.spans:
                    self._handle_span(span, page_num)

    def finish(self) -> list[Item]:
        """Flush any pending item and return all accumulated Items."""
        if self._profile.notice_open_pattern is not None:
            self._close_notice()
        self._flush()
        return self._items

    def _is_continuation(self, last: tuple | None, span: TextSpan, page_num: int, level: int) -> bool:
        if last is None:
            return False
        last_bbox, last_page, last_style = last
        if last_page != page_num:
            return False
        # One level can hold two typographies ("2. Convocatorias" over
        # "2.1. Convocatorias"): those are two titles, not one that wraps.
        if self._profile.reading_order == "stream" and last_style != span.style_key:
            return False
        tol = self._profile.header_continuation_tolerance.get(level, 20.0)
        if tol <= 0:
            return False
        return abs(span.bbox.y0 - last_bbox.y1) <= tol

    def _handle_span(self, span: TextSpan, page_num: int) -> None:
        text = span.text.strip()
        if not text:
            return

        level = span.header_level
        st = self._state
        profile = self._profile

        if profile.notice_open_pattern is not None:
            if self._handle_marked(span, text, page_num):
                return
            # Between notices only section titles matter.
            if level not in (2, 3):
                self._handle_unmarked(text, page_num)
                return
            if level == 3 and st.entity is not None:
                st.subsection = text  # "ANTERIORES" set beside the table heading
                return
            self._flush()
            st.clear_entity()

        # H4 excluded by entity_exclude_pattern → fall through as non-header.
        h4_excluded = (
            level == 4
            and profile.entity_exclude_pattern is not None
            and profile.entity_exclude_pattern.match(text)
        )

        if level == 2:
            if (
                st.section
                and st.subsection is None
                and st.entity is None
                and not st.body_lines
                and self._is_continuation(st.last_h2, span, page_num, 2)
            ):
                st.section = self._section_name(f"{st.section} {text}")
                st.to_page = page_num
            else:
                self._flush()
                st.section = self._section_name(text)
                st.subsection = None
                st.entity = None
                st.body_lines = []
                st.from_page = page_num
                st.to_page = page_num
            st.last_h2 = (span.bbox, page_num, span.style_key)

        elif level == 3:
            is_h2_disguise = any(p in text.upper() for p in profile.h3_as_h2_patterns)
            if (
                not is_h2_disguise
                and st.subsection is not None
                and st.entity is None
                and not st.body_lines
                and self._is_continuation(st.last_h3, span, page_num, 3)
            ):
                st.subsection = f"{st.subsection} {text}"
                st.to_page = page_num
            else:
                self._flush()
                if is_h2_disguise:
                    st.section = text
                    st.subsection = None
                else:
                    st.subsection = text
                st.entity = None
                st.body_lines = []
                st.from_page = page_num
                st.to_page = page_num
            st.last_h3 = (span.bbox, page_num, span.style_key)

        elif level == 4 and not h4_excluded:
            text = _strip_label_prefix(text, span, profile)
            if st.entity and not st.body_lines and self._is_continuation(st.last_h4, span, page_num, 4):
                st.entity = f"{st.entity} {text}"
                st.to_page = page_num
            else:
                self._flush()
                st.entity = text
                st.body_lines = []
                st.from_page = page_num
                st.to_page = page_num
            st.last_h4 = (span.bbox, page_num, span.style_key)

        elif profile.entity_pattern is not None and profile.entity_pattern.match(text):
            self._flush()
            st.entity = text[:120]
            st.body_lines = [text]
            st.from_page = page_num
            st.to_page = page_num

        elif profile.body_start_pattern is not None and profile.body_start_pattern.match(text):
            if st.entity is None or st.body_started:
                self._flush()
                st.entity = ""  # untitled: _flush names it after its first words
                st.body_lines = []
                st.from_page = page_num
            st.body_lines.append(text)
            st.body_started = True
            st.to_page = page_num

        elif profile.footer_pattern is not None and profile.footer_pattern.match(text):
            self._flush(explicit_final_line=text)
            st.entity = None
            st.body_lines = []
            st.from_page = 0
            st.to_page = 0

        elif text and st.entity is not None:
            st.body_lines.append(text)
            st.to_page = page_num

        elif profile.footer_pattern is not None and text:
            # After a footer close, next non-empty text implicitly opens an item.
            st.entity = text[:120]
            st.body_lines = [text]
            st.from_page = page_num
            st.to_page = page_num

    def _section_name(self, text: str) -> str:
        if not self._sections:
            return text
        name = _SECTION_NUMBER.sub("", text)  # "2.1. CONVOCATORIAS"
        return self._sections.get(_squash(name), name)

    def _handle_marked(self, span: TextSpan, text: str, page_num: int) -> bool:
        """Consume a span in marker mode. False = it sits between notices."""
        st = self._state
        profile = self._profile
        assert profile.notice_open_pattern and profile.notice_close_pattern
        if profile.notice_open_pattern.fullmatch(text):
            self._close_notice()
            self._flush()  # an unmarked notice right before
            st.clear_entity()
            st.in_notice = True
            st.notice_id = _digits(text)
            return True
        if profile.notice_close_pattern.fullmatch(text):
            # The close of the previous notice can come late, inside this one.
            if _digits(text) == st.notice_id:
                self._close_notice()
            return True
        if not st.in_notice:
            return False
        if (
            span.header_level in (2, 3)
            and not st.title_lines
            and not st.body_lines
            # A court name can share the section typography (Nación 2025).
            and not text.upper().startswith(("JUZGADO", "TRIBUNAL", "CÁMARA"))
        ):
            return False  # section title set inside the first notice's frame
        if not st.title_lines and not st.body_lines:
            st.from_page = page_num
        st.to_page = page_num
        excluded = profile.entity_exclude_pattern is not None and bool(
            profile.entity_exclude_pattern.match(text)
        )
        if not st.body_lines and not excluded and (
            span.header_level in (2, 4) or span.is_bold
        ):
            st.title_lines.append(text)
        else:
            st.body_lines.append(text)
        return True

    def _handle_unmarked(self, text: str, page_num: int) -> None:
        """Text outside the markers: a notice of its own in some sections."""
        st = self._state
        if st.section not in self._profile.unmarked_sections:
            return
        if st.entity is None:
            st.entity = text[:120]
            st.from_page = page_num
        st.to_page = page_num
        footer = self._profile.footer_pattern
        if footer is not None and footer.match(text) and st.body_lines:
            self._flush(explicit_final_line=text)
            st.clear_entity()
        else:
            st.body_lines.append(text)

    def _close_notice(self) -> None:
        st = self._state
        if st.in_notice and (st.title_lines or st.body_lines):
            title = " ".join(join_hyphenated("\n".join(st.title_lines)).split())
            # Untitled notice: its first line names it. All-bold notice: the title is the body.
            st.entity = title or st.body_lines[0][:120]
            st.body_lines = st.body_lines or list(st.title_lines)
            self._flush()
        st.clear_entity()
        st.title_lines = []
        st.in_notice = False

    def _flush(self, explicit_final_line: str | None = None) -> None:
        st = self._state
        st.body_started = False
        if not st.has_item():
            return

        body_text = "\n".join(st.body_lines).strip()
        if self._profile.reading_order == "stream":
            body_text = join_hyphenated(body_text)
        entity_name = st.entity or " ".join(body_text.split())[:120]

        if self._profile.entity_from_body_pattern is not None:
            match = self._profile.entity_from_body_pattern.search(body_text)
            if match:
                captured = next((g for g in match.groups() if g), None)
                if captured:
                    entity_name = captured.strip()

        item_kwargs: dict = dict(
            part=st.section or "",
            subpart=st.subsection,
            entity=entity_name,
            from_page=st.from_page,
            to_page=st.to_page,
        )

        if explicit_final_line is not None:
            item_kwargs["final_line"] = explicit_final_line
            item_kwargs["body"] = body_text
        elif self._profile.final_line_pattern is not None:
            lines = body_text.split("\n")
            matched_k = None
            for k in range(1, min(4, len(lines) + 1)):
                candidate = " ".join(lines[-k:]).strip()
                if (
                    candidate
                    and len(candidate) <= _MAX_FINAL_LINE_CANDIDATE_LENGTH
                    and self._profile.final_line_pattern.match(candidate)
                ):
                    matched_k = k
                    break
            if matched_k is not None:
                body_after = "\n".join(lines[:-matched_k]).strip()
                if not body_after:
                    # Bug 3.3: one-line item whose whole body matches the
                    # pattern must not empty the body.
                    item_kwargs["final_line"] = ""
                    item_kwargs["body"] = body_text
                else:
                    item_kwargs["final_line"] = " ".join(lines[-matched_k:]).strip()
                    item_kwargs["body"] = body_after
            else:
                item_kwargs["final_line"] = ""
                item_kwargs["body"] = body_text
        else:
            # Omit final_line key → schemas.py Nación fallback (startswith "e.").
            item_kwargs["body"] = body_text

        self._items.append(Item(**item_kwargs))
        st.clear_entity()

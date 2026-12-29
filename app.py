"""JNTUH B.Tech R25 regulation Q&A app."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import streamlit as st
from pypdf import PdfReader
from pypdf.errors import PdfReadError


DISCLAIMER = (
    "Informational guidance only. Confirm special cases with your college "
    "exam branch."
)
NOT_FOUND = (
    "I couldn't find this rule in the loaded document, so I can't verify it "
    "from this source."
)
STOP_WORDS = {
    "a", "about", "am", "an", "and", "are", "as", "at", "be", "but", "by",
    "can", "do", "does", "for", "from", "get", "give", "has", "have", "how",
    "i", "if", "in", "into", "is", "it", "many", "me", "my", "of", "on", "or",
    "required", "should", "so", "tell", "that", "the", "their", "them",
    "there", "these", "this", "to", "under", "what", "when", "where",
    "which", "who", "why", "will", "with", "would", "you", "your",
}
TOKEN_ALIASES = {
    "cia": "cie",
    "continuous": "cie",
    "internal": "cie",
    "assessment": "cie",
    "external": "see",
    "examination": "see",
    "exam": "see",
    "credits": "credit",
    "marks": "mark",
    "subjects": "subject",
    "courses": "course",
    "rules": "rule",
}
UNSUPPORTED_TOPICS = {
    "attendance": re.compile(r"\b(attendance|attend|presence)\b", re.I),
    "promotion": re.compile(r"\b(promot(?:e|ed|ion)|year[- ]to[- ]year)\b", re.I),
    "backlog": re.compile(r"\b(backlog|backlogs|carryover|carry[- ]over)\b", re.I),
    "supplementary": re.compile(r"\b(supplementary|supplementary exam)\b", re.I),
    "sgpa": re.compile(r"\b(sgpa|semester grade point)\b", re.I),
    "cgpa": re.compile(r"\b(cgpa|cumulative grade point)\b", re.I),
    "grading": re.compile(r"\b(grading|grade point|grade scale)\b", re.I),
}
DEFAULT_PDF = Path(__file__).with_name("R25_Regulations.pdf")
APP_VERSION = "student-friendly-grounded-answers-v2"


@dataclass(frozen=True)
class Passage:
    text: str
    page: int


@dataclass(frozen=True)
class RankedPassage:
    passage: Passage
    score: float
    matched_terms: int


@dataclass(frozen=True)
class Course:
    semester: int
    code: str
    title: str
    credits: int
    page: int


def _tokens(text: str) -> list[str]:
    return [
        TOKEN_ALIASES.get(token, token)
        for token in re.findall(r"[a-z0-9]+", text.lower())
    ]


def _query_phrases(question: str) -> list[str]:
    return re.findall(
        r"\b[A-Z][a-z0-9&-]*(?:\s+(?:and|of|for|in)\s+[A-Z][a-z0-9&-]*"
        r"|\s+[A-Z][a-z0-9&-]*)+\b",
        question,
    )


def simplify_source_sentence(text: str) -> str:
    """Make common syllabus phrasing more conversational without adding facts."""
    simplified = re.sub(r"\s+", " ", text).strip().lstrip("\uf0b7•- ").strip()
    tree_objective = re.search(
        r"construct and analyze tree-based data structures such as (.+?) "
        r"for efficient data organization",
        simplified,
        re.IGNORECASE,
    )
    if tree_objective:
        examples = tree_objective.group(1).rstrip(" .")
        return (
            f"You'll study tree structures, including {examples}, and how "
            "they help organize data efficiently."
        )
    substitutions = (
        (r"\bThe student will be able to\b", "You will be able to"),
        (r"\bStudents will be able to\b", "You will be able to"),
        (r"\bThe student will\b", "You will"),
        (r"\bStudents will\b", "You will"),
        (r"\bimplement\b", "build"),
        (r"\bimplementation\b", "how to build it"),
        (r"\butilize\b", "use"),
        (r"\butilizes\b", "uses"),
        (r"\bdemonstrate an understanding of\b", "understand"),
        (r"\bwith respect to\b", "for"),
        (r"\bin order to\b", "to"),
    )
    for pattern, replacement in substitutions:
        simplified = re.sub(pattern, replacement, simplified, flags=re.IGNORECASE)
    if simplified:
        simplified = simplified[0].upper() + simplified[1:]
    return simplified


def split_into_chunks(text: str, page_number: int) -> list[Passage]:
    """Make small, page-aware chunks without combining distant PDF sections."""
    normalized = text.replace("\r", "\n")
    segments = re.split(r"(?<=[.!?])\s+|\n+", normalized)
    chunks: list[Passage] = []
    current = ""

    for segment in segments:
        clean = re.sub(r"\s+", " ", segment).strip()
        if not clean:
            continue

        if len(f"{current} {clean}".strip()) > 650 and current:
            chunks.append(Passage(current.strip(), page_number))
            current = ""

        if len(clean) > 700:
            if current:
                chunks.append(Passage(current.strip(), page_number))
                current = ""
            for start in range(0, len(clean), 560):
                piece = clean[start : start + 650].strip()
                if piece:
                    chunks.append(Passage(piece, page_number))
            continue
        current = f"{current} {clean}".strip()

    if current:
        chunks.append(Passage(current.strip(), page_number))
    return chunks


def extract_pdf_passages(pdf_bytes: bytes) -> list[Passage]:
    """Extract text from each page of a text-based PDF."""
    reader = PdfReader(BytesIO(pdf_bytes))
    passages: list[Passage] = []
    extracted_characters = 0

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        extracted_characters += len(page_text.strip())
        passages.extend(split_into_chunks(page_text, page_number))

    if not extracted_characters:
        raise ValueError(
            "No selectable text was found. This may be a scanned PDF; "
            "upload a text-based copy."
        )
    return passages


def extract_courses(pdf_bytes: bytes) -> list[Course]:
    """Read the semester course tables at the start of the supplied PDF."""
    reader = PdfReader(BytesIO(pdf_bytes))
    courses: list[Course] = []
    code_pattern = re.compile(r"(?<!\w)(\d{7}|2540EXL3)(?!\w)")
    course_area_pattern = re.compile(
        r"\b(?:BS|ES|PC|HSMC|SC|MS|PS|PE|OE|MC|VAC|SD)\s+"
        r"\d+\s+\d+\s+\d+\s+(\d+)\s+40\s+60\s+100\b",
        re.IGNORECASE,
    )

    for page_number, page in enumerate(reader.pages[:8], start=1):
        page_text = page.extract_text() or ""
        semester_matches = list(re.finditer(
            r"\b(?:I|II|III|IV|1|2|3|4)\s+SEMESTER\b",
            page_text,
            re.IGNORECASE,
        ))
        if not semester_matches:
            continue
        semester_names = {"I": 1, "II": 2, "III": 3, "IV": 4}
        semester_label = semester_matches[-1].group(0).split()[0].upper()
        semester = int(semester_label) if semester_label.isdigit() else semester_names[semester_label]
        matches = list(code_pattern.finditer(page_text))

        for index, code_match in enumerate(matches):
            row_end = matches[index + 1].start() if index + 1 < len(matches) else len(page_text)
            row = page_text[code_match.end() : row_end]
            area_match = course_area_pattern.search(row)
            if not area_match:
                continue
            title = re.sub(r"\s+", " ", row[: area_match.start()]).strip()
            title = re.sub(r"^(?:Theory|Laboratory|Mandatory Course|Value added Course)\s+", "", title, flags=re.IGNORECASE)
            if not title or title.lower() in {"course title", "title"}:
                continue
            courses.append(
                Course(
                    semester=semester,
                    code=code_match.group(1),
                    title=title,
                    credits=int(area_match.group(1)),
                    page=page_number,
                )
            )
    return courses


@st.cache_data(show_spinner=False)
def load_default_document(
    file_path: str,
    modified_ns: int,
    file_size: int,
) -> tuple[list[Passage], list[Course]]:
    """Cache extracted source data until the bundled PDF changes."""
    del modified_ns, file_size
    pdf_bytes = Path(file_path).read_bytes()
    return extract_pdf_passages(pdf_bytes), extract_courses(pdf_bytes)


def rank_passages(question: str, passages: list[Passage]) -> list[RankedPassage]:
    """Rank chunks with BM25 and require meaningful query-term coverage."""
    query_terms = list(dict.fromkeys(
        term for term in _tokens(question)
        if term not in STOP_WORDS and len(term) > 1 and not term.isdigit()
    ))
    if len(query_terms) < 2:
        return []

    tokenized = [
        [
            term for term in _tokens(passage.text)
            if term not in STOP_WORDS and len(term) > 1 and not term.isdigit()
        ]
        for passage in passages
    ]
    document_frequency = {
        term: sum(term in set(document) for document in tokenized)
        for term in query_terms
    }
    average_length = max(
        sum(map(len, tokenized)) / max(len(tokenized), 1),
        1,
    )
    ranked: list[RankedPassage] = []
    for passage, terms in zip(passages, tokenized):
        counts = {term: terms.count(term) for term in query_terms}
        matched = [term for term, count in counts.items() if count]
        coverage = len(matched) / len(query_terms)
        if coverage < 0.5:
            continue
        score = 0.0
        for term in matched:
            df = document_frequency[term]
            inverse_frequency = max(
                0.0,
                math.log(
                    1 + (len(passages) - df + 0.5) / (df + 0.5)
                ),
            )
            frequency = counts[term]
            length_norm = frequency + 1.2 * (
                1 - 0.75 + 0.75 * len(terms) / average_length
            )
            score += inverse_frequency * (
                frequency * 2.2 / max(length_norm, 1e-9)
            )
        ranked.append(RankedPassage(passage, score * coverage, len(matched)))

    ranked.sort(
        key=lambda item: (item.score, item.matched_terms),
        reverse=True,
    )
    return ranked[:3]


def clause_reference(text: str) -> str | None:
    match = re.search(
        r"\b(?:clause|section|regulation|rule)\s+"
        r"(?:no\.?\s*)?(\d+(?:\.\d+)*(?:[A-Z])?)\b",
        text,
        re.IGNORECASE,
    )
    return f"Clause {match.group(1)}" if match else None


def answer_for(
    question: str,
    passages: list[Passage],
    courses: list[Course] | None = None,
) -> dict[str, object]:
    """Return a concise source excerpt or an explicit not-found result."""
    normalized_question = question.lower()
    full_text = " ".join(passage.text.lower() for passage in passages)
    is_syllabus = (
        "course structure" in full_text
        and "applicable from 2025-26" in full_text
    )

    for topic_pattern in UNSUPPORTED_TOPICS.values():
        if topic_pattern.search(question) and is_syllabus:
            return {"found": False}

    semester_match = re.search(
        r"\b(?:sem(?:ester)?\s*(i{1,3}|iv|[1-8])|"
        r"(i{1,3}|iv)\s+semester)\b",
        normalized_question,
    )
    asks_for_course_list = any(
        word in normalized_question for word in ("subject", "course", "paper")
    )
    if semester_match and asks_for_course_list:
        semester_label = semester_match.group(1) or semester_match.group(2)
        roman_semesters = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
        semester_number = (
            int(semester_label)
            if semester_label.isdigit()
            else roman_semesters[semester_label.lower()]
        )
        semester_courses = [
            course for course in (courses or []) if course.semester == semester_number
        ]
        if semester_courses:
            return {
                "found": True,
                "course_list": [
                    f"{course.title} ({course.credits} cr.)"
                    for course in semester_courses
                ],
                "page": semester_courses[0].page,
                "clause": None,
            }
        return {"found": False}

    if "credit" in {
        term for term in _tokens(question) if term not in STOP_WORDS
    } and asks_for_course_list:
        for course in courses or []:
            if course.title.lower() in normalized_question:
                return {
                    "found": True,
                    "excerpt": f"{course.title}: {course.credits} credits.",
                    "page": course.page,
                    "clause": None,
                }
        return {"found": False}

    results = rank_passages(question, passages)
    if not results or results[0].score < 0.8:
        return {"found": False}

    passage = results[0].passage
    query_terms = {
        term for term in _tokens(question) if term not in STOP_WORDS
    }

    if "cie" in query_terms and "see" in query_terms:
        marks = re.search(
            r"Total Theory\s+1\s+\d+.*?"
            r"\s(?:BS|ES|PC|HSMC|SC|MS|PS|PE|OE|MC|VAC)\s+"
            r"\d+\s+\d+\s+\d+\s+\d+\s+(\d+)\s+(\d+)\s+(\d+)",
            passage.text,
            re.IGNORECASE,
        )
        if marks:
            internal, external, total = marks.groups()
            return {
                "found": True,
                "excerpt": (
                    f"Internal (CIA): {internal} marks; External (SEE): "
                    f"{external} marks; total: {total}."
                ),
                "page": passage.page,
                "clause": clause_reference(passage.text),
            }

    if "credit" in query_terms:
        for phrase in _query_phrases(question):
            title_match = re.search(re.escape(phrase), passage.text, re.IGNORECASE)
            if not title_match:
                continue
            row = passage.text[title_match.end() : title_match.end() + 140]
            credits = re.search(
                r"\s(?:BS|ES|PC|HSMC|SC|MS|PS|PE|OE|MC|VAC)\s+"
                r"\d+\s+\d+\s+\d+\s+(\d+)\b",
                row,
                re.IGNORECASE,
            )
            if credits:
                return {
                    "found": True,
                    "excerpt": f"{phrase}: {credits.group(1)} credits.",
                    "page": passage.page,
                    "clause": clause_reference(passage.text),
                }

    sentence_candidates: list[tuple[float, str, Passage]] = []
    for candidate_passage in (result.passage for result in results):
        sentences = re.split(r"(?<=[.!?])\s+|\n+", candidate_passage.text)
        for sentence in sentences:
            cleaned = simplify_source_sentence(sentence)
            sentence_terms = {
                term for term in _tokens(cleaned)
                if term not in STOP_WORDS
            }
            overlap = sentence_terms & query_terms
            if len(overlap) < 2:
                continue
            coverage = len(overlap) / max(len(query_terms), 1)
            if coverage >= 0.6:
                sentence_candidates.append((coverage, cleaned, candidate_passage))
    if not sentence_candidates:
        return {"found": False}
    sentence_candidates.sort(key=lambda result: result[0], reverse=True)
    _, excerpt, cited_passage = sentence_candidates[0]
    if len(excerpt) > 420:
        excerpt = excerpt[:417].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return {
        "found": True,
        "excerpt": excerpt,
        "page": cited_passage.page,
        "clause": clause_reference(cited_passage.text),
    }


def _render_answer(result: dict[str, object]) -> None:
    if not result["found"]:
        st.write(NOT_FOUND)
        st.caption(DISCLAIMER)
        return

    if "course_list" in result:
        st.markdown("**Answer:**")
        for course in result["course_list"]:
            st.markdown(f"- {course}")
        st.caption(f"Reference: PDF page {result['page']}")
        st.caption(DISCLAIMER)
        return

    excerpt = str(result["excerpt"])
    st.markdown(f"**In simple terms:** {excerpt}")
    clause = result["clause"]
    reference = f"{clause} · " if clause else ""
    st.caption(f"Reference: {reference}PDF page {result['page']}")
    st.caption(DISCLAIMER)


def main() -> None:
    st.set_page_config(
        page_title="R25 Academic Assistant",
        page_icon="📘",
        layout="wide",
    )
    st.title("R25 Academic Assistant")
    st.caption("JNTUH B.Tech · R25 · Regular · AY 2025–26")
    st.write(
        "Ask about the loaded document and get a concise, source-grounded answer."
    )

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if st.session_state.get("app_version") != APP_VERSION:
        st.session_state.messages = []
        st.session_state.app_version = APP_VERSION
    if not DEFAULT_PDF.is_file():
        st.error("The bundled R25_Regulations.pdf file is missing.")
        return

    try:
        passages, courses = load_default_document(
            str(DEFAULT_PDF),
            DEFAULT_PDF.stat().st_mtime_ns,
            DEFAULT_PDF.stat().st_size,
        )
    except (PdfReadError, ValueError, OSError) as error:
        st.error(f"Could not read R25_Regulations.pdf: {error}")
        return

    document_text = " ".join(passage.text.lower() for passage in passages)
    if "course structure" in document_text and "applicable from 2025-26" in document_text:
        st.info(
            "The bundled PDF is a course-structure and syllabus document, "
            "not the full academic regulations. Regulation rules absent from "
            "it will receive a not-found response."
        )

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.write(message["content"])
            else:
                _render_answer(message["content"])

    question = st.chat_input("Ask a question about the R25 document…")
    if question:
        st.session_state.messages.append({"role": "user", "content": question})
        result = answer_for(question, passages, courses)
        st.session_state.messages.append(
            {"role": "assistant", "content": result}
        )
        st.rerun()


if __name__ == "__main__":
    main()

"""Parse an uploaded mission brief into ordered passages with stable paragraph IDs.

Accepted inputs are UTF-8 TXT, text-bearing PDF and DOCX. Each format is first
read into lines that keep their original location (TXT line, PDF page and line,
DOCX paragraph index). One segmenter then turns those lines into passages:

- Labeled briefs number their paragraphs as "[n] Heading" followed by body
  lines. The label is the paragraph ID. A label line with text and no body
  lines is a body without a heading.
- Unlabeled briefs are split at blank lines (TXT, PDF) or at Word paragraphs
  (DOCX). Paragraph IDs 1..n are assigned in document order as parser metadata.

Lines before the first labeled paragraph are the preamble. A preamble line
"Document revision: X" is the revision label the document states about itself;
registration compares it with the upload metadata.

Unreadable input raises UnreadableBrief with the reason. Nothing is guessed.
"""

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import unicodedata
import zipfile
from xml.etree import ElementTree

MEDIA_TYPES = {
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
LABEL = re.compile(r"^\[(\d{1,4})\]\s*(.*)$")
STATED_REVISION = re.compile(r"^Document revision:\s*(\S+)\s*$", re.IGNORECASE)
# A sentence ends at . ! or ? followed by whitespace and an uppercase letter,
# digit or opening quote. Times such as 12:00:00Z have no space, so they stay whole.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘(])")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UnreadableBrief(ValueError):
    """The upload cannot be read into passages; the reason is in the message."""


@dataclass(frozen=True)
class Line:
    text: str
    locator: str  # where the line is in the original file


@dataclass(frozen=True)
class Passage:
    paragraph: int  # stable paragraph ID
    body: str
    heading: str | None
    locator: str  # original location, e.g. "lines 4-5" or "page 1, lines 3-4"

    @property
    def sentences(self):
        return split_sentences(self.body)


@dataclass(frozen=True)
class ParsedBrief:
    file_name: str
    media_type: str
    sha256: str
    labeled: bool
    passages: tuple[Passage, ...]
    preamble: tuple[str, ...] = field(default=())
    stated_revision: str | None = None

    def passage(self, paragraph):
        return next((p for p in self.passages if p.paragraph == paragraph), None)


def normalize(text):
    """Canonical form for comparing copied text: NFKC, straight quotes, single spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"',
                                         "”": '"', "–": "-", "—": "-",
                                         " ": " "}))
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text):
    return [s.strip() for s in SENTENCE_END.split(normalize(text)) if s.strip()]


def read_lines(data: bytes, suffix: str):
    if suffix == ".txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UnreadableBrief(f"TXT is not UTF-8: {exc}") from exc
        return [Line(line.rstrip(), f"line {n}")
                for n, line in enumerate(text.splitlines(), 1)]
    if suffix == ".pdf":
        return pdf_lines(data)
    if suffix == ".docx":
        return docx_lines(data)
    raise UnreadableBrief(f"Unsupported file type {suffix!r}; use TXT, PDF or DOCX")


def pdf_lines(data):
    from io import BytesIO

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise UnreadableBrief("PDF is encrypted")
        pages = [(n, page.extract_text() or "") for n, page in enumerate(reader.pages, 1)]
    except PdfReadError as exc:
        raise UnreadableBrief(f"PDF cannot be read: {exc}") from exc
    if not any(text.strip() for _, text in pages):
        raise UnreadableBrief("PDF has no text layer (scanned or image-only); OCR is not run")
    lines = []
    for number, text in pages:
        lines.extend(Line(line.rstrip(), f"page {number}, line {n}")
                     for n, line in enumerate(text.splitlines(), 1))
        lines.append(Line("", f"page {number}, end"))  # a page break ends a paragraph
    return lines


def docx_lines(data):
    from io import BytesIO

    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise UnreadableBrief(f"DOCX cannot be read: {exc}") from exc
    lines = []
    for n, paragraph in enumerate(root.iter(WORD_NS + "p"), 1):
        parts = []
        for node in paragraph.iter():
            if node.tag == WORD_NS + "t":
                parts.append(node.text or "")
            elif node.tag in (WORD_NS + "br", WORD_NS + "cr"):
                parts.append("\n")
            elif node.tag == WORD_NS + "tab":
                parts.append("\t")
        for line in "".join(parts).split("\n"):
            lines.append(Line(line.rstrip(), f"paragraph {n}"))
        lines.append(Line("", f"paragraph {n}, end"))  # each Word paragraph is a block
    return lines


def span(locators):
    """'line 4' + 'line 5' -> 'lines 4-5'; other locators are joined as they are."""
    first, last = locators[0], locators[-1]
    if first == last:
        return first
    a, b = re.fullmatch(r"(.*?)(\d+)", first), re.fullmatch(r"(.*?)(\d+)", last)
    if a and b and a.group(1) == b.group(1):
        return f"{a.group(1).strip()}s {a.group(2)}-{b.group(2)}"
    return f"{first} to {last}"


def blocks(lines):
    """Runs of non-blank lines."""
    current = []
    for line in lines:
        if line.text.strip():
            current.append(line)
        elif current:
            yield current
            current = []
    if current:
        yield current


def segment(lines):
    """Return (labeled, preamble lines, passages)."""
    labeled = any(LABEL.match(line.text.strip()) for line in lines)
    if not labeled:
        # The preamble of an unlabeled brief is only a leading "Document revision:" line.
        passages, preamble = [], []
        for block in blocks(lines):
            if not passages and not preamble and all(
                    STATED_REVISION.match(line.text.strip()) for line in block):
                preamble.extend(line.text.strip() for line in block)
                continue
            body = " ".join(line.text.strip() for line in block)
            passages.append(Passage(len(passages) + 1, normalize(body), None,
                                    span([line.locator for line in block])))
        return False, preamble, passages

    preamble, groups = [], []
    for line in lines:
        match = LABEL.match(line.text.strip())
        if match:
            groups.append((int(match.group(1)), match.group(2).strip(), line, []))
        elif groups:
            groups[-1][3].append(line)
        elif line.text.strip():
            preamble.append(line.text.strip())
    passages, seen = [], []
    for number, rest, label_line, body_lines in groups:
        if number < 1 or (seen and number <= seen[-1]):
            raise UnreadableBrief(f"Paragraph label [{number}] at {label_line.locator} "
                                  "is not in increasing order")
        seen.append(number)
        body = [line for line in body_lines if line.text.strip()]
        if body:
            heading, text = rest or None, " ".join(line.text.strip() for line in body)
        else:
            heading, text = None, rest
        if not text:
            raise UnreadableBrief(f"Paragraph [{number}] at {label_line.locator} has no text")
        locators = [label_line.locator] + [line.locator for line in body]
        passages.append(Passage(number, normalize(text), heading and normalize(heading),
                                span(locators)))
    return True, preamble, passages


def parse_brief(data: bytes, file_name: str) -> ParsedBrief:
    """Parse uploaded bytes once. Raises UnreadableBrief for input that cannot be used."""
    suffix = Path(file_name).suffix.lower()
    if suffix not in MEDIA_TYPES:
        raise UnreadableBrief(f"Unsupported file type {suffix or '(none)'!r}; "
                              "use TXT, PDF or DOCX")
    if not data:
        raise UnreadableBrief("The file is empty")
    labeled, preamble, passages = segment(read_lines(data, suffix))
    if not passages:
        raise UnreadableBrief("No passages found in the document")
    stated = [m.group(1) for m in map(STATED_REVISION.match, preamble) if m]
    if len(set(stated)) > 1:
        raise UnreadableBrief(f"The document states more than one revision: {stated}")
    return ParsedBrief(file_name=Path(file_name).name, media_type=MEDIA_TYPES[suffix],
                       sha256=hashlib.sha256(data).hexdigest(), labeled=labeled,
                       passages=tuple(passages), preamble=tuple(preamble),
                       stated_revision=stated[0] if stated else None)


def read_brief(path) -> ParsedBrief:
    path = Path(path)
    return parse_brief(path.read_bytes(), path.name)

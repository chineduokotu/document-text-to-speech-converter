"""
Intelligent PDF Processing & Layout Analysis Engine.

Features:
- Extracts text preserving reading order and layout
- Tracks exact page numbers and bounding boxes
- Detects visual elements (diagrams, charts, figures)
- Universal Document Sectioning:
    1. Reads native PDF bookmarks (Chapters/Sections)
    2. Fallback heuristic detection for academic papers & reports (Abstract, Intro, Methods, Results, Conclusion)
    3. Auto-partitioning for unstructured long documents (Smart Audio Episodes)
"""

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import pymupdf as fitz


@dataclass
class VisualElement:
    """Represents an extracted diagram, figure, or chart from a PDF page."""
    element_id: str
    page_number: int
    bbox: List[float]  # [x0, y0, x1, y1]
    image_bytes: bytes
    format: str = "png"
    ai_narration: Optional[str] = None


@dataclass
class DocumentSection:
    """Represents a logical unit: Chapter, Academic Section, or Smart Audio Episode."""
    title: str
    start_page: int
    end_page: int
    section_type: str = "chapter"  # 'chapter', 'academic_section', 'audio_episode'
    text: str = ""
    word_count: int = 0
    diagram_count: int = 0


@dataclass
class DocumentPage:
    """Represents a structured document page with page index, text, and visual assets."""
    page_number: int
    text: str
    visual_elements: List[VisualElement] = field(default_factory=list)
    word_count: int = 0


@dataclass
class AnalyzedDocument:
    """Complete analyzed document structure."""
    filename: str
    total_pages: int
    total_words: int
    pages: List[DocumentPage]
    sections: List[DocumentSection] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def get_full_narration_text(self, include_diagram_narration: bool = True) -> str:
        """Returns the complete reading text, integrating visual narrations where detected."""
        full_sections = []
        for p in self.pages:
            full_sections.append(f"--- Page {p.page_number} ---")
            if p.text.strip():
                full_sections.append(p.text.strip())
            if include_diagram_narration:
                for v in p.visual_elements:
                    if v.ai_narration:
                        full_sections.append(f"[Visual Description: {v.ai_narration}]")
        return "\n\n".join(full_sections)


class IntelligentPDFAnalyzer:
    """
    Advanced PDF Analyzer using PyMuPDF with Universal Sectioning.
    """

    COMMON_ACADEMIC_HEADINGS = [
        "abstract", "introduction", "background", "literature review",
        "related work", "methodology", "methods", "materials and methods",
        "system architecture", "implementation", "experiments", "results",
        "discussion", "evaluation", "conclusion", "conclusions", "references", "appendix"
    ]

    def __init__(self, min_image_width: int = 150, min_image_height: int = 150):
        self.min_image_width = min_image_width
        self.min_image_height = min_image_height

    def analyze(self, file_path: str | Path) -> AnalyzedDocument:
        """Analyze a PDF document, extract pages, visual elements, and detect logical sections/chapters."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF file not found: {path}")

        # Parse from bytes so malformed PDFs cannot retain a Windows file handle.
        with fitz.open(stream=path.read_bytes(), filetype="pdf") as doc:
            pages: List[DocumentPage] = []
            total_words = 0

            # Step 1: Extract all pages and visual elements
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                page_num = page_idx + 1

                # Extract text preserving reading order
                text_blocks = page.get_text("blocks")
                sorted_blocks = sorted(text_blocks, key=lambda b: (b[1], b[0]))
                page_text = "\n\n".join(
                    b[4].strip() for b in sorted_blocks if b[6] == 0 and b[4].strip()
                )

                word_count = len(page_text.split())
                total_words += word_count

                # Extract visual elements
                visual_elements: List[VisualElement] = []
                image_list = page.get_images(full=True)

                for img_index, img_info in enumerate(image_list):
                    xref = img_info[0]
                    base_image = doc.extract_image(xref)
                    if not base_image:
                        continue

                    width = base_image.get("width", 0)
                    height = base_image.get("height", 0)
                    image_bytes = base_image.get("image", b"")
                    image_ext = base_image.get("ext", "png")

                    if width >= self.min_image_width and height >= self.min_image_height:
                        rects = page.get_image_rects(xref)
                        bbox = [rects[0].x0, rects[0].y0, rects[0].x1, rects[0].y1] if rects else [0, 0, width, height]

                        visual_elem = VisualElement(
                            element_id=f"p{page_num}_img{img_index + 1}",
                            page_number=page_num,
                            bbox=bbox,
                            image_bytes=image_bytes,
                            format=image_ext,
                        )
                        visual_elements.append(visual_elem)

                doc_page = DocumentPage(
                    page_number=page_num,
                    text=page_text,
                    visual_elements=visual_elements,
                    word_count=word_count,
                )
                pages.append(doc_page)

            # Step 2: Detect Chapters and Sections
            sections = self._detect_sections(doc, pages)

            metadata = doc.metadata or {}

            return AnalyzedDocument(
                filename=path.name,
                total_pages=len(pages),
                total_words=total_words,
                pages=pages,
                sections=sections,
                metadata=metadata,
            )

    def _detect_sections(self, doc: fitz.Document, pages: List[DocumentPage]) -> List[DocumentSection]:
        """
        Universal Section Detector:
        1. Native Table of Contents (Bookmarks)
        2. Heading / Academic Section match
        3. Smart Audio Episode Partitioning (fallback for unstructured documents)
        """
        total_pages = len(pages)
        if total_pages == 0:
            return []

        # Strategy 1: Check Native PDF Bookmarks / Outline
        toc = [item for item in doc.get_toc() if 1 <= item[2] <= total_pages]
        if toc:
            # Parent bookmarks include their nested subsections; avoid overlapping ranges.
            level = min(item[0] for item in toc)
            headings = {}
            for item in toc:
                if item[0] == level:
                    headings.setdefault(item[2], item[1].strip())
            starts = sorted(headings)
            sections = []
            if starts[0] > 1:
                sections.append(self._build_section("Front Matter", 1, starts[0] - 1, pages, "chapter"))
            for index, start_page in enumerate(starts):
                end_page = starts[index + 1] - 1 if index + 1 < len(starts) else total_pages
                sections.append(self._build_section(headings[start_page], start_page, end_page, pages, "chapter"))
            return sections

        # Strategy 2: Academic & Report Heading Pattern Search
        academic_matches = []
        for p in pages:
            lines = p.text.split("\n")[:10]  # Check first few lines of each page
            for line in lines:
                clean_line = line.strip().lower()
                clean_line = re.sub(r'^[0-9IVX\.\s\-]+', '', clean_line).strip()
                for heading in self.COMMON_ACADEMIC_HEADINGS:
                    if clean_line == heading or (len(clean_line) < 40 and clean_line.startswith(heading)):
                        if not academic_matches or academic_matches[-1][1] != p.page_number:
                            academic_matches.append((line.strip(), p.page_number))
                        break

        if len(academic_matches) >= 2:
            sections = []
            if academic_matches[0][1] > 1:
                sections.append(self._build_section("Front Matter", 1, academic_matches[0][1] - 1, pages, "academic_section"))
            for i, (head_title, start_p) in enumerate(academic_matches):
                if i < len(academic_matches) - 1:
                    next_p = max(start_p, academic_matches[i + 1][1] - 1)
                else:
                    next_p = total_pages
                sections.append(self._build_section(head_title, start_p, next_p, pages, "academic_section"))
            return sections

        # Strategy 3: Smart Audio Episode Partitioning (Fallback)
        # Groups long documents into 4-page listening episodes (~5-7 minutes each)
        if total_pages > 4:
            sections = []
            chunk_size = 4
            ep_num = 1
            for start_p in range(1, total_pages + 1, chunk_size):
                end_p = min(start_p + chunk_size - 1, total_pages)
                title = f"Part {ep_num}: Pages {start_p}-{end_p}"
                sections.append(self._build_section(title, start_p, end_p, pages, "audio_episode"))
                ep_num += 1
            return sections

        # Single section for short documents (1-4 pages)
        return [self._build_section("Full Document", 1, total_pages, pages, "document")]

    def _build_section(
        self,
        title: str,
        start_p: int,
        end_p: int,
        pages: List[DocumentPage],
        sec_type: str,
    ) -> DocumentSection:
        """Helper to compute aggregate words, diagrams, and text for a section."""
        sec_pages = pages[start_p - 1:end_p]
        combined_text = "\n\n".join(p.text for p in sec_pages if p.text)
        word_count = sum(p.word_count for p in sec_pages)
        diagram_count = sum(len(p.visual_elements) for p in sec_pages)

        return DocumentSection(
            title=title,
            start_page=start_p,
            end_page=end_p,
            section_type=sec_type,
            text=combined_text,
            word_count=word_count,
            diagram_count=diagram_count,
        )

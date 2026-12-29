"""
============================================
 PDF Generator — Travel Itinerary to PDF
============================================
Converts the generated Markdown itinerary into
a clean, downloadable PDF file using ReportLab.

This module is used by app.py to provide the
"Download as PDF" feature.
============================================
"""

# ── Imports ──────────────────────────────────────────────
import html
import io
import os
import re
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
)


# ══════════════════════════════════════════════════════════
#  FONT REGISTRATION (Unicode support)
# ══════════════════════════════════════════════════════════

_FONT_CANDIDATES = [
    (
        "SegoeUI",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/segoeuii.ttf",
        "C:/Windows/Fonts/segoeuiz.ttf",
    ),
    (
        "Arial",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/ariali.ttf",
        "C:/Windows/Fonts/arialbi.ttf",
    ),
    (
        "DejaVuSans",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
    ),
]

_WINANSI_FALLBACK_CODES = set(range(32, 127)) | set(range(160, 256)) | {
    0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026, 0x20AC,
}

_SYMBOL_FALLBACKS = {
    "₹": "Rs.",
    "₩": "KRW ",
    "฿": "THB ",
    "₫": "VND ",
    "₱": "PHP ",
    "₺": "TRY ",
    "≈": "~",
    "×": "x",
    "→": "->",
    "←": "<-",
    "–": "-",
    "—": "-",
    "•": "-",
}


def _register_pdf_fonts():
    """Register a Unicode TTF font family when available, else fall back to Helvetica."""
    for family, regular_path, bold_path, italic_path, bold_italic_path in _FONT_CANDIDATES:
        if not (os.path.exists(regular_path) and os.path.exists(bold_path)):
            continue
        try:
            regular_name = family
            bold_name = f"{family}-Bold"
            italic_name = f"{family}-Italic" if os.path.exists(italic_path) else regular_name
            bold_italic_name = (
                f"{family}-BoldItalic" if os.path.exists(bold_italic_path) else bold_name
            )

            regular_font = TTFont(regular_name, regular_path)
            bold_font = TTFont(bold_name, bold_path)
            pdfmetrics.registerFont(regular_font)
            pdfmetrics.registerFont(bold_font)

            if italic_name != regular_name:
                pdfmetrics.registerFont(TTFont(italic_name, italic_path))
            if bold_italic_name != bold_name:
                pdfmetrics.registerFont(TTFont(bold_italic_name, bold_italic_path))

            pdfmetrics.registerFontFamily(
                family,
                normal=regular_name,
                bold=bold_name,
                italic=italic_name,
                boldItalic=bold_italic_name,
            )

            supported_codes = (
                set(regular_font.face.charToGlyph.keys())
                & set(bold_font.face.charToGlyph.keys())
            )
            return regular_name, bold_name, supported_codes
        except Exception:
            continue

    return "Helvetica", "Helvetica-Bold", _WINANSI_FALLBACK_CODES


# ══════════════════════════════════════════════════════════
#  STYLE CONFIGURATION
# ══════════════════════════════════════════════════════════

def _get_styles(regular_font="Helvetica", bold_font="Helvetica-Bold"):
    """Create custom paragraph styles for the PDF."""
    styles = getSampleStyleSheet()

    # Title style — large, bold, dark blue
    styles.add(ParagraphStyle(
        name="TripTitle",
        parent=styles["Heading1"],
        fontName=bold_font,
        fontSize=22,
        spaceAfter=12,
        textColor=HexColor("#203A43"),
    ))

    # Section heading style — medium, bold, teal
    styles.add(ParagraphStyle(
        name="SectionHeading",
        parent=styles["Heading2"],
        fontName=bold_font,
        fontSize=14,
        spaceBefore=16,
        spaceAfter=8,
        textColor=HexColor("#2C5364"),
    ))

    # Sub-heading style — for Day headings
    styles.add(ParagraphStyle(
        name="SubHeading",
        parent=styles["Heading3"],
        fontName=bold_font,
        fontSize=12,
        spaceBefore=12,
        spaceAfter=6,
        textColor=HexColor("#203A43"),
    ))

    # Body text style
    styles.add(ParagraphStyle(
        name="BodyText2",
        parent=styles["Normal"],
        fontName=regular_font,
        fontSize=10,
        leading=14,
        spaceAfter=4,
    ))

    # Small footer style
    styles.add(ParagraphStyle(
        name="Footer",
        parent=styles["Normal"],
        fontName=regular_font,
        fontSize=8,
        textColor=HexColor("#7a8b9a"),
        alignment=1,  # center
    ))

    return styles


# ══════════════════════════════════════════════════════════
#  MARKDOWN TABLE PARSER
# ══════════════════════════════════════════════════════════

def _parse_md_table(text):
    """
    Parse a markdown table string into a list of rows.
    Each row is a list of cell strings.

    Args:
        text (str): Markdown table text.

    Returns:
        list[list[str]]: Parsed table data.
    """
    rows = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            continue
        # Skip separator rows like |---|---|
        if re.match(r"^\|[\s\-:|]+\|$", line):
            continue
        cells = [cell.strip() for cell in line.split("|")[1:-1]]
        if cells:
            rows.append(cells)
    return rows


# ══════════════════════════════════════════════════════════
#  CLEAN TEXT — remove markdown formatting for PDF
# ══════════════════════════════════════════════════════════

def _clean_text(text, supported_codes=None):
    """Remove markdown formatting and sanitize Unicode/XML for ReportLab."""
    # Remove bold and italic markers, and backticks
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    text = text.replace("`", "")

    # Normalize HTML <br> tags into line breaks before escaping XML characters
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = html.unescape(text)

    # Normalize typographic hyphens/dashes, spaces, and invisible formatters
    text = re.sub(r"[\u2010\u2011\u2012\u2015\u2212]", "-", text)
    text = re.sub(r"[\u00a0\u2000-\u200a\u202f\u205f]", " ", text)
    text = re.sub(r"[\u200b-\u200f\ufe0e\ufe0f]", "", text)

    # Filter or replace any character missing from the active PDF font (prevents black boxes)
    if supported_codes is not None:
        cleaned_chars = []
        for ch in text:
            if ch == "\n" or ord(ch) in supported_codes:
                cleaned_chars.append(ch)
            elif ch in _SYMBOL_FALLBACKS:
                cleaned_chars.append(_SYMBOL_FALLBACKS[ch])
        text = "".join(cleaned_chars)

    # Collapse extra spaces within each line caused by stripped emojis
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)

    # Escape XML (&, <, >) then restore ReportLab self-closing <br/> tags
    return escape(text).replace("\n", "<br/>")


# ══════════════════════════════════════════════════════════
#  MAIN FUNCTION — generate PDF bytes
# ══════════════════════════════════════════════════════════

def generate_pdf(itinerary_text, destination="Travel Plan"):
    """
    Convert a Markdown itinerary into a PDF file.

    Args:
        itinerary_text (str) : The full itinerary in Markdown format.
        destination    (str) : Destination name (used in the title).

    Returns:
        bytes : The PDF file content as bytes, ready for download.
    """
    # ── Create an in-memory buffer for the PDF ───────────
    buffer = io.BytesIO()

    # ── Set up the PDF document ──────────────────────────
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )

    regular_font, bold_font, supported_codes = _register_pdf_fonts()
    styles = _get_styles(regular_font, bold_font)
    elements = []

    # ── Title ────────────────────────────────────────────
    elements.append(Paragraph(
        f"Travel Plan — {_clean_text(destination, supported_codes)}",
        styles["TripTitle"],
    ))
    elements.append(HRFlowable(
        width="100%", thickness=2,
        color=HexColor("#2C5364"), spaceAfter=12,
    ))

    # ── Process the Markdown line by line ────────────────
    lines = itinerary_text.split("\n")
    i = 0

    while i < len(lines):
        line = lines[i].strip()

        # Skip empty lines
        if not line:
            i += 1
            continue

        # Skip horizontal rules
        if line == "---":
            elements.append(Spacer(1, 8))
            elements.append(HRFlowable(
                width="100%", thickness=1,
                color=HexColor("#e0e0e0"), spaceAfter=8,
            ))
            i += 1
            continue

        # ── H2 heading (## Section) ──────────────────────
        if line.startswith("## "):
            heading_text = _clean_text(line[3:], supported_codes)
            elements.append(Paragraph(heading_text, styles["SectionHeading"]))
            i += 1
            continue

        # ── H3 heading (### Day X) ───────────────────────
        if line.startswith("### "):
            heading_text = _clean_text(line[4:], supported_codes)
            elements.append(Paragraph(heading_text, styles["SubHeading"]))
            i += 1
            continue

        # ── Markdown table ───────────────────────────────
        if line.startswith("|"):
            # Collect all consecutive table lines
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1

            table_text = "\n".join(table_lines)
            table_data = _parse_md_table(table_text)

            if table_data and len(table_data) > 0:
                # Create a ReportLab table
                # Clean text in cells
                cleaned_data = []
                for row in table_data:
                    cleaned_row = [_clean_text(cell, supported_codes) for cell in row]
                    cleaned_data.append(cleaned_row)

                # Determine column widths based on number of columns
                num_cols = len(cleaned_data[0])
                available_width = doc.width
                col_widths = [available_width / num_cols] * num_cols

                # Wrap cell text in Paragraphs for text wrapping
                para_data = []
                for row_idx, row in enumerate(cleaned_data):
                    para_row = []
                    for cell in row:
                        if row_idx == 0:
                            # Header row — bold
                            para_row.append(Paragraph(
                                f"<b>{cell}</b>",
                                styles["BodyText2"],
                            ))
                        else:
                            para_row.append(Paragraph(
                                cell, styles["BodyText2"],
                            ))
                    para_row.extend(
                        [Paragraph("", styles["BodyText2"])]
                        * (num_cols - len(para_row))
                    )
                    para_data.append(para_row)

                t = Table(para_data, colWidths=col_widths)
                t.setStyle(TableStyle([
                    # Header row styling
                    ("BACKGROUND", (0, 0), (-1, 0), HexColor("#2C5364")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#ffffff")),
                    # Alternating row colors
                    ("BACKGROUND", (0, 1), (-1, -1), HexColor("#f9fbfd")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                     [HexColor("#ffffff"), HexColor("#f0f4f8")]),
                    # Grid
                    ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#d0d8e0")),
                    # Padding
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    # Alignment
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                elements.append(Spacer(1, 4))
                elements.append(t)
                elements.append(Spacer(1, 8))

            continue

        # ── Bullet points ────────────────────────────────
        if line.startswith(("- ", "• ", "* ")):
            bullet_text = _clean_text(line[2:], supported_codes)
            elements.append(Paragraph(
                f"• {bullet_text}",
                styles["BodyText2"],
            ))
            i += 1
            continue

        # ── Regular text ─────────────────────────────────
        text = _clean_text(line, supported_codes)
        if text:
            elements.append(Paragraph(text, styles["BodyText2"]))

        i += 1

    # ── Footer ───────────────────────────────────────────
    elements.append(Spacer(1, 24))
    elements.append(HRFlowable(
        width="100%", thickness=1,
        color=HexColor("#e0e0e0"), spaceAfter=8,
    ))
    elements.append(Paragraph(
        "Generated by AI Travel Planner — Powered by Groq & Streamlit",
        styles["Footer"],
    ))

    # ── Build the PDF ────────────────────────────────────
    doc.build(elements)

    # ── Return the bytes ─────────────────────────────────
    buffer.seek(0)
    return buffer.getvalue()

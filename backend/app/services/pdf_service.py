import re
from typing import List


_UNICODE_REPLACEMENTS = {
    "\u2014": "--",
    "\u2013": "-",
    "\u2212": "-",
    "\u00d7": "x",
    "\u2192": "->",
    "\u2022": "-",
    "\u00b2": "^2",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2026": "...",
}


def _to_pdf_ascii(text: str) -> str:
    for src, dst in _UNICODE_REPLACEMENTS.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _escape_pdf_string(text: str) -> str:
    clean = _to_pdf_ascii(text)
    return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _strip_markdown_inline(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = text.replace("`", "")
    return text


def _wrap_line(text: str, max_chars: int, indent: str = "") -> List[str]:
    clean = _to_pdf_ascii(text).strip()
    if not clean:
        return [""]
    words = clean.split()
    lines: List[str] = []
    current = ""
    effective_max = max(20, max_chars - len(indent))
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= effective_max:
            current = candidate
        else:
            if current:
                lines.append(f"{indent}{current}")
            while len(word) > effective_max:
                lines.append(f"{indent}{word[:effective_max]}")
                word = word[effective_max:]
            current = word
    if current:
        lines.append(f"{indent}{current}")
    return lines


def _split_bold_prefix(raw_line: str) -> tuple[str, str]:
    """Extract a leading '**Label:** rest' pair so the label can render in bold."""
    m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", raw_line.strip())
    if not m:
        return "", _strip_markdown_inline(raw_line)
    return _strip_markdown_inline(m.group(1)), _strip_markdown_inline(m.group(2))


def render_markdown_to_pdf(title: str, markdown_text: str) -> bytes:
    """Render plain-English report Markdown into a clean multi-page PDF 1.4 document."""
    styled_lines: List[tuple[str, str, str]] = []
    for raw_line in markdown_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            styled_lines.append(("spacer", "", ""))
        elif stripped.startswith("# ") and not stripped.startswith("## "):
            # Title banner already rendered at top of page 1
            continue
        elif stripped.startswith("## "):
            styled_lines.append(("heading", _strip_markdown_inline(stripped[3:]), ""))
        elif stripped.startswith("  - ") or raw_line.startswith("  - "):
            lead, rest = _split_bold_prefix(stripped[2:])
            combined = f"{lead} {rest}".strip() if lead else rest
            wrapped = _wrap_line(f"- {combined}", max_chars=84, indent="    ")
            for idx, w in enumerate(wrapped):
                styled_lines.append(("body", w, lead if idx == 0 else ""))
        elif stripped.startswith("- "):
            lead, rest = _split_bold_prefix(stripped[2:])
            combined = f"{lead} {rest}".strip() if lead else rest
            wrapped = _wrap_line(f"- {combined}", max_chars=86, indent="  ")
            for idx, w in enumerate(wrapped):
                styled_lines.append(("body", w, lead if idx == 0 else ""))
        else:
            body = _strip_markdown_inline(stripped)
            for w in _wrap_line(body, max_chars=88):
                styled_lines.append(("body", w, ""))

    # Build pages (US Letter: 612 x 792 pt)
    pages_ops: List[List[str]] = []
    current_ops: List[str] = []
    y = 742.0
    margin_x = 48.0

    def _start_page(first_page: bool) -> float:
        nonlocal current_ops
        current_ops = []
        if first_page:
            # Navy header banner
            current_ops.append("0.059 0.090 0.165 rg 0 726 612 66 re f")
            current_ops.append("BT /F2 15 Tf 1 1 1 rg 48 762 Td (" + _escape_pdf_string(title[:76]) + ") Tj ET")
            current_ops.append(
                "BT /F1 9.5 Tf 0.796 0.835 0.882 rg 48 742 Td ("
                + _escape_pdf_string("DataPulse Verified Business Analytics Report (Plain English -- Full Dataset Summary)")
                + ") Tj ET"
            )
            return 696.0
        return 744.0

    y = _start_page(first_page=True)

    for kind, text, bold_lead in styled_lines:
        needed = 22.0 if kind == "heading" else (8.0 if kind == "spacer" else 14.5)
        if y - needed < 56.0:
            pages_ops.append(current_ops)
            y = _start_page(first_page=False)

        if kind == "spacer":
            y -= 7.0
            continue

        if kind == "heading":
            y -= 6.0
            # Accent blue heading + subtle underline
            current_ops.append(
                f"BT /F2 12 Tf 0.145 0.388 0.922 rg {margin_x:.1f} {y:.1f} Td ({_escape_pdf_string(text)}) Tj ET"
            )
            y -= 5.0
            current_ops.append(
                f"0.886 0.910 0.941 RG 0.8 w {margin_x:.1f} {y:.1f} m 564.0 {y:.1f} l S"
            )
            y -= 15.0
        elif bold_lead and bold_lead in text:
            prefix, remainder = text.split(bold_lead, 1)
            ops_parts = [
                f"BT 0.059 0.090 0.165 rg {margin_x:.1f} {y:.1f} Td ",
            ]
            if prefix:
                ops_parts.append(f"/F1 10 Tf ({_escape_pdf_string(prefix)}) Tj ")
            ops_parts.append(f"/F2 10 Tf ({_escape_pdf_string(bold_lead)}) Tj ")
            if remainder:
                ops_parts.append(f"/F1 10 Tf ({_escape_pdf_string(remainder)}) Tj ")
            ops_parts.append("ET")
            current_ops.append("".join(ops_parts))
            y -= 14.0
        else:
            current_ops.append(
                f"BT /F1 10 Tf 0.059 0.090 0.165 rg {margin_x:.1f} {y:.1f} Td ({_escape_pdf_string(text)}) Tj ET"
            )
            y -= 14.0

    pages_ops.append(current_ops)

    total_pages = len(pages_ops)
    for idx, ops in enumerate(pages_ops, start=1):
        footer = f"Page {idx} of {total_pages} -- Generated by DataPulse"
        ops.append("0.886 0.910 0.941 RG 0.5 w 48 40 m 564 40 l S")
        ops.append(
            f"BT /F1 8.5 Tf 0.392 0.455 0.545 rg 48 26 Td ({_escape_pdf_string(footer)}) Tj ET"
        )

    # Assemble PDF 1.4 object table
    objects: List[bytes] = []

    def _add_obj(data: bytes) -> int:
        objects.append(data)
        return len(objects)

    catalog_id = _add_obj(b"")  # placeholder 1
    pages_id = _add_obj(b"")    # placeholder 2
    font_reg_id = _add_obj(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    font_bold_id = _add_obj(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )

    page_ids: List[int] = []
    for ops in pages_ops:
        stream_bytes = ("\n".join(ops) + "\n").encode("latin-1", errors="replace")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream"
        )
        content_id = _add_obj(content_obj)
        page_obj = (
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(_add_obj(page_obj))

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")
    )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = [0]
    for idx, obj_bytes in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj_bytes)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)

"""章阁 - 导出为纯文本 / Word / PDF。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import rich
from .model import Library

# ---------------------------------------------------------------- 数据结构


@dataclass
class Block:
    level: int                      # 1=部 2=卷 3=章
    title: str
    html: str = ""
    images: list[Path] = field(default_factory=list)


@dataclass
class Doc:
    book_title: str
    author: str
    blocks: list[Block]


# ---------------------------------------------------------------- 范围收集


# ---------------------------------------------------------------- 小工具


def _title_in_body(title: str, html: str) -> bool:
    """正文首行与章节标题重复时，导出不再额外印一遍标题。"""
    if not title or not html:
        return False
    body = rich.plain_text(html).strip()
    if not body:
        return False
    first = body.splitlines()[0].strip().replace("　", " ")
    head = title.strip()
    if first == head:
        return True
    for sep in (" ", "：", ":", "、", "·", "—", "-", "（", "("):
        if first.startswith(head + sep):
            return True
    return False


def _images_of(lib: Library, node: dict) -> list[Path]:
    out = []
    for item in node.get("images", []):
        p = lib.image_path(item)
        if p.exists():
            out.append(p)
    return out


def collect(lib: Library, scope_type: str, scope_id: str = "") -> Doc:
    """scope_type: book / part / volume / chapter"""
    book = lib.data.get("book", {})
    doc = Doc(book_title=book.get("title") or "未命名", author=book.get("author") or "", blocks=[])

    def add_part(part: dict, with_title: bool = True) -> None:
        vols = part.get("volumes", [])
        if with_title:
            doc.blocks.append(Block(1, part.get("title", ""), part.get("outline", ""),
                                    _images_of(lib, part)))
        for vol in vols:
            add_volume(vol, with_title=True)

    def add_volume(vol: dict, with_title: bool = True) -> None:
        if with_title:
            doc.blocks.append(Block(2, vol.get("title", ""), vol.get("outline", ""),
                                    _images_of(lib, vol)))
        for chap in vol.get("chapters", []):
            add_chapter(chap)

    def add_chapter(chap: dict) -> None:
        doc.blocks.append(Block(3, chap.get("title", ""), chap.get("content", ""),
                                _images_of(lib, chap)))

    if scope_type == "book":
        for part in lib.parts():
            add_part(part)
    elif scope_type == "part":
        part, _, _ = lib.find(scope_id)
        if part is not None:
            add_part(part)
    elif scope_type == "volume":
        _, vol, _ = lib.find(scope_id)
        if vol is not None:
            add_volume(vol)
    elif scope_type == "chapter":
        _, _, chap = lib.find(scope_id)
        if chap is not None:
            add_chapter(chap)
    return doc


# ---------------------------------------------------------------- 纯文本


def export_txt(lib: Library, scope_type: str, scope_id: str, out_path: str,
               include_outline: bool = False) -> Path:
    doc = collect(lib, scope_type, scope_id)
    lines: list[str] = []
    lines.append(doc.book_title)
    if doc.author:
        lines.append(f"作者：{doc.author}")
    lines.append("")

    for block in doc.blocks:
        if block.level == 1:
            lines.append("")
            lines.append("=" * 30)
            lines.append(block.title)
            lines.append("=" * 30)
            lines.append("")
            if include_outline and block.html:
                lines.append(rich.plain_text(block.html))
                lines.append("")
        elif block.level == 2:
            lines.append("")
            lines.append(f"—— {block.title} ——")
            lines.append("")
            if include_outline and block.html:
                lines.append(rich.plain_text(block.html))
                lines.append("")
        else:
            if not _title_in_body(block.title, block.html):
                lines.append(block.title)
                lines.append("")
            if block.html:
                lines.append(rich.plain_text(block.html))
            lines.append("")
            lines.append("")

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------- Word


def export_docx(lib: Library, scope_type: str, scope_id: str, out_path: str,
                include_outline: bool = False) -> Path:
    from docx import Document as DocxDocument
    from docx.shared import Inches, Pt

    docdata = collect(lib, scope_type, scope_id)
    doc = DocxDocument()
    style = doc.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(11)

    doc.add_heading(docdata.book_title, level=0)
    if docdata.author:
        doc.add_paragraph(f"作者：{docdata.author}")

    def add_rich(html: str) -> None:
        for kind, spans in rich.parse_blocks(html):
            para = doc.add_paragraph()
            if kind == "h3":
                para.style = doc.styles["Heading 4"] if "Heading 4" in [s.name for s in doc.styles] else para.style
            for text, styles in spans:
                run = para.add_run(text)
                if "b" in styles:
                    run.bold = True
                if "i" in styles:
                    run.italic = True

    for block in docdata.blocks:
        if block.level == 1:
            doc.add_page_break()
            doc.add_heading(block.title, level=1)
        elif block.level == 2:
            doc.add_heading(block.title, level=2)
        else:
            if not _title_in_body(block.title, block.html):
                doc.add_heading(block.title, level=3)
            if block.html:
                add_rich(block.html)
            for img in block.images:
                try:
                    doc.add_picture(str(img), width=Inches(5.6))
                except Exception:
                    pass
            continue
        if include_outline and block.html:
            add_rich(block.html)
        for img in block.images:
            try:
                doc.add_picture(str(img), width=Inches(6.0))
            except Exception:
                pass

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    return path


# ---------------------------------------------------------------- PDF

_CN_FONT_CACHE: str | None = None


def _register_cn_font() -> str:
    """注册中文字体，返回字体名。找不到就退回 Helvetica（会丢中文，但不会崩）。"""
    global _CN_FONT_CACHE
    if _CN_FONT_CACHE:
        return _CN_FONT_CACHE
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    candidates = [
        ("C:/Windows/Fonts/simhei.ttf", 0),
        ("C:/Windows/Fonts/msyh.ttc", 0),
        ("C:/Windows/Fonts/msyhbd.ttc", 0),
        ("C:/Windows/Fonts/simsun.ttc", 0),
        ("C:/Windows/Fonts/simkai.ttf", 0),
        ("C:/Windows/Fonts/Deng.ttf", 0),
    ]
    for path, index in candidates:
        if not Path(path).exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("CNFont", path, subfontIndex=index))
            _CN_FONT_CACHE = "CNFont"
            return "CNFont"
        except Exception:
            continue
    _CN_FONT_CACHE = "Helvetica"
    return "Helvetica"


def export_pdf(lib: Library, scope_type: str, scope_id: str, out_path: str,
               include_outline: bool = False) -> Path:
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer)

    font = _register_cn_font()
    docdata = collect(lib, scope_type, scope_id)

    styles = {
        "book": ParagraphStyle("book", fontName=font, fontSize=24, leading=34,
                               alignment=TA_CENTER, spaceAfter=12),
        "l1": ParagraphStyle("l1", fontName=font, fontSize=18, leading=26,
                             alignment=TA_CENTER, spaceBefore=16, spaceAfter=14),
        "l2": ParagraphStyle("l2", fontName=font, fontSize=15, leading=22,
                             spaceBefore=12, spaceAfter=8),
        "l3": ParagraphStyle("l3", fontName=font, fontSize=13, leading=20,
                             spaceBefore=10, spaceAfter=8),
        "body": ParagraphStyle("body", fontName=font, fontSize=11, leading=20,
                               firstLineIndent=22, wordWrap="CJK", spaceAfter=6),
        "bodyh": ParagraphStyle("bodyh", fontName=font, fontSize=12, leading=20,
                                wordWrap="CJK", spaceAfter=6, spaceBefore=8),
        "meta": ParagraphStyle("meta", fontName=font, fontSize=11, leading=18,
                               alignment=TA_CENTER, spaceAfter=20),
    }

    def rich_to_flowables(html: str) -> list:
        flow = []
        for kind, spans in rich.parse_blocks(html):
            text = "".join(t for t, _ in spans)
            if not text.strip():
                flow.append(Spacer(1, 6))
                continue
            markup = []
            for chunk, styles_ in spans:
                safe = chunk.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                if "b" in styles_:
                    safe = f"<b>{safe}</b>"
                if "i" in styles_:
                    safe = f"<i>{safe}</i>"
                markup.append(safe)
            style = styles["bodyh"] if kind == "h3" else styles["body"]
            flow.append(Paragraph("".join(markup), style))
        return flow

    def image_flowable(path: Path, max_w: float):
        try:
            from PIL import Image as PILImage
            with PILImage.open(path) as im:
                w, h = im.size
            if w <= 0 or h <= 0:
                return None
            width = min(max_w, 160 * mm)
            height = width * h / w
            if height > 200 * mm:
                height = 200 * mm
                width = height * w / h
            return Image(str(path), width=width, height=height)
        except Exception:
            return None

    story: list = [Paragraph(docdata.book_title, styles["book"])]
    if docdata.author:
        story.append(Paragraph(f"作者：{docdata.author}", styles["meta"]))
    story.append(Spacer(1, 10))

    frame_w = A4[0] - 40 * mm
    for block in docdata.blocks:
        if block.level == 1:
            story.append(PageBreak())
            story.append(Paragraph(block.title, styles["l1"]))
        elif block.level == 2:
            story.append(Paragraph(block.title, styles["l2"]))
        else:
            if not _title_in_body(block.title, block.html):
                story.append(Paragraph(block.title, styles["l3"]))
            story.extend(rich_to_flowables(block.html))
            for img in block.images:
                fl = image_flowable(img, frame_w)
                if fl is not None:
                    story.append(Spacer(1, 6))
                    story.append(fl)
                    story.append(Spacer(1, 6))
            continue
        if include_outline and block.html:
            story.extend(rich_to_flowables(block.html))
        for img in block.images:
            fl = image_flowable(img, frame_w)
            if fl is not None:
                story.append(Spacer(1, 6))
                story.append(fl)
                story.append(Spacer(1, 6))

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=20 * mm, bottomMargin=20 * mm,
                            title=docdata.book_title, author=docdata.author)

    def on_page(canvas, doc_):
        canvas.setFont(font, 9)
        canvas.drawCentredString(A4[0] / 2, 12 * mm, f"— {doc_.page} —")

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return path


# ---------------------------------------------------------------- 统一入口


def default_filename(lib: Library, scope_type: str, scope_id: str, fmt: str) -> str:
    book = (lib.data.get("book", {}).get("title") or "小说").strip()
    book = re.sub(r'[\\/:*?"<>|]', "_", book)
    label = {"book": "全书", "part": "部", "volume": "卷", "chapter": "章"}[scope_type]
    if scope_type != "book":
        node = lib.node(scope_id)
        if node is not None:
            name = re.sub(r'[\\/:*?"<>|]', "_", node.get("title", ""))
            label = f"{label}_{name}"
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    return f"{book}_{label}_{stamp}.{fmt}"


def do_export(lib: Library, scope_type: str, scope_id: str, fmt: str,
              out_path: str, include_outline: bool = False) -> Path:
    fmt = fmt.lower()
    if fmt == "txt":
        return export_txt(lib, scope_type, scope_id, out_path, include_outline)
    if fmt == "docx":
        return export_docx(lib, scope_type, scope_id, out_path, include_outline)
    if fmt == "pdf":
        return export_pdf(lib, scope_type, scope_id, out_path, include_outline)
    raise ValueError(f"不支持的格式: {fmt}")

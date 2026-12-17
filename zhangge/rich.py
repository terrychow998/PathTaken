"""章阁 - 富文本子集处理。

内部存储格式为 HTML 子集：

    <h3>小标题</h3>
    <p>正文，支持 <b>粗体</b> 与 <i>斜体</i></p>

块级只保留 p / h3；行内只保留 b / i。编辑器内每按一次回车即一个新段落。
"""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

BLOCK_TAGS = ("p", "h1", "h2", "h3")


# ---------------------------------------------------------------- 工具函数


def _linecol(index) -> tuple[int, int]:
    """把 tkinter 的 '12.5' 文本索引拆成 (行号, 列号)，均从 1 / 0 起。"""
    index = str(index)
    if "." in index:
        line, col = index.split(".")
        try:
            return int(line), int(col)
        except ValueError:
            return 1, 0
    return 1, 0


def _build_inline(line: str, styles: list[set[str]]) -> str:
    """按样式分段，生成行内 HTML。"""
    parts: list[str] = []
    i, n = 0, len(line)
    while i < n:
        cur = styles[i]
        j = i
        while j < n and styles[j] == cur:
            j += 1
        chunk = escape(line[i:j])
        if "b" in cur:
            chunk = f"<b>{chunk}</b>"
        if "i" in cur:
            chunk = f"<i>{chunk}</i>"
        parts.append(chunk)
        i = j
    return "".join(parts)


# ---------------------------------------------------------------- 导出到存储


def from_text_widget(widget) -> str:
    """把 tkinter Text 控件内容序列化成 HTML 子集字符串。"""
    text = widget.get("1.0", "end-1c")
    if not text:
        return ""
    lines = text.split("\n")
    prefix = [0]
    for line in lines:
        prefix.append(prefix[-1] + len(line) + 1)
    total = len(text)

    def to_abs(index: str) -> int:
        line, col = _linecol(index)
        if line - 1 >= len(lines):
            return total
        return prefix[line - 1] + min(col, len(lines[line - 1]))

    marks: dict[str, list[tuple[int, int]]] = {"b": [], "i": [], "h": []}
    for tag in marks:
        ranges = widget.tag_ranges(tag)
        for i in range(0, len(ranges), 2):
            start = to_abs(str(ranges[i]))
            end = to_abs(str(ranges[i + 1]))
            if end > start:
                marks[tag].append((start, end))

    out: list[str] = []
    for idx, line in enumerate(lines):
        seg_start = prefix[idx]
        seg_end = seg_start + len(line)
        styles: list[set[str]] = [set() for _ in line]
        for tag, ranges in marks.items():
            for start, end in ranges:
                a = max(start, seg_start)
                b = min(end, seg_end)
                for pos in range(a, b):
                    styles[pos - seg_start].add(tag)
        if not line.strip():
            out.append("<p></p>")
            continue
        is_head = bool(styles) and "h" in styles[0]
        inline = _build_inline(line, styles)
        out.append(f"<h3>{inline}</h3>" if is_head else f"<p>{inline}</p>")
    return "".join(out)


# ---------------------------------------------------------------- 存储到编辑器


class _BlockParser(HTMLParser):
    """把 HTML 子集解析成 [(块类型, [(文本, 样式集合), ...]), ...]。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, list[tuple[str, set[str]]]]] = []
        self._kind: str | None = None
        self._spans: list[tuple[str, set[str]]] = []
        self._styles: list[str] = []

    def handle_starttag(self, tag: str, attrs):  # noqa: D102
        tag = tag.lower()
        if tag in BLOCK_TAGS:
            self._flush()
            self._kind = "h3" if tag in ("h1", "h2", "h3") else "p"
        elif tag in ("b", "strong"):
            self._styles.append("b")
        elif tag in ("i", "em"):
            self._styles.append("i")
        elif tag == "br":
            self._open_if_needed()
            self._spans.append(("", set(self._styles)))

    def handle_endtag(self, tag: str):  # noqa: D102
        tag = tag.lower()
        if tag in BLOCK_TAGS:
            self._flush()
        elif tag in ("b", "strong") and "b" in self._styles:
            self._styles.remove("b")
        elif tag in ("i", "em") and "i" in self._styles:
            self._styles.remove("i")

    def handle_data(self, data: str):  # noqa: D102
        if not data:
            return
        self._open_if_needed()
        self._spans.append((data, set(self._styles)))

    def _open_if_needed(self) -> None:
        if self._kind is None:
            self._kind = "p"

    def _flush(self) -> None:
        if self._kind is not None:
            self.blocks.append((self._kind, self._spans))
            self._spans = []
            self._kind = None

    def close(self):  # noqa: D102
        super().close()
        self._flush()


def parse_blocks(html: str) -> list[tuple[str, list[tuple[str, set[str]]]]]:
    if not html:
        return []
    parser = _BlockParser()
    parser.feed(html)
    parser.close()
    return parser.blocks


def to_text_widget(widget, html: str) -> None:
    """把 HTML 子集写回 tkinter Text 控件（清空后重写）。"""
    widget.delete("1.0", "end")
    blocks = parse_blocks(html)
    first = True
    for kind, spans in blocks:
        if not first:
            widget.insert("end", "\n")
        first = False
        for chunk, styles in spans:
            start = widget.index("end-1c")
            widget.insert("end", chunk)
            end = widget.index("end-1c")
            if "b" in styles:
                widget.tag_add("b", start, end)
            if "i" in styles:
                widget.tag_add("i", start, end)
            if kind == "h3":
                widget.tag_add("h", start, end)


# ---------------------------------------------------------------- 纯文本 / 统计


def plain_paragraphs(html: str) -> list[tuple[str, str]]:
    """返回 [(块类型, 纯文本), ...]，用于导出 txt / docx / pdf。"""
    result: list[tuple[str, str]] = []
    for kind, spans in parse_blocks(html):
        text = "".join(chunk for chunk, _ in spans)
        result.append((kind, text))
    return result


def plain_text(html: str, blank_line_between: bool = True) -> str:
    sep = "\n\n" if blank_line_between else "\n"
    return sep.join(text for _, text in plain_paragraphs(html))


_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_EN_WORD = re.compile(r"[A-Za-z0-9_']+")


def count_words(html: str) -> tuple[int, int]:
    """返回 (总字符数(不含空白), 汉字数)。"""
    text = plain_text(html, blank_line_between=False)
    chars = len(re.sub(r"\s", "", text))
    han = len(_CJK.findall(text))
    return chars, han


def to_html_document(title: str, html: str) -> str:
    """简单包装成完整 HTML（用于预览/导出）。"""
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{escape(title)}</title>"
        "<style>body{font-family:'Microsoft YaHei',sans-serif;line-height:1.9;"
        "max-width:820px;margin:40px auto;padding:0 20px;color:#222}"
        "h3{font-size:1.15em;margin:1.6em 0 .6em}p{margin:.75em 0;text-indent:2em}"
        "</style></head><body>"
        f"<h1>{escape(title)}</h1>{html}</body></html>"
    )

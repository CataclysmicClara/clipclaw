"""The built-in user guide: docs/guide/guide.md, shown in a window.

The guide is plain Markdown so it can be read and edited on GitHub too.
Only the parts of Markdown the guide uses are understood: headings,
paragraphs, **bold**, `code`, [links](https://...), bullet and numbered
lists, tables, code blocks and pictures on a line of their own.
"""

from __future__ import annotations

import re
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import messagebox, ttk
except ImportError:  # reading the guide's text needs no window
    tk = None  # type: ignore[assignment]

GUIDE_NAME = "guide.md"


def guide_dir() -> Optional[Path]:
    """Where the guide is: inside the installed package, or in the
    repository's docs/guide folder when running from a checkout."""
    here = Path(__file__).resolve().parent
    for folder in (here / "assets" / "guide", here.parents[1] / "docs" / "guide"):
        if (folder / GUIDE_NAME).is_file():
            return folder
    return None


def guide_text() -> Optional[str]:
    folder = guide_dir()
    if not folder:
        return None
    return (folder / GUIDE_NAME).read_text(encoding="utf-8")


# ------------------------------------------------------------------ parsing


@dataclass
class Block:
    kind: str  # heading, para, bullets, numbers, table, code, image
    level: int = 0
    text: str = ""
    items: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    src: str = ""


_IMAGE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)\)$")
_BULLET = re.compile(r"^[-*] +(.*)$")
_NUMBER = re.compile(r"^\d+[.)] +(.*)$")
_HEADING = re.compile(r"^(#{1,6}) +(.*?) *#*$")


def parse(md: str) -> List[Block]:
    """Turn the guide's Markdown into a list of blocks."""
    blocks: List[Block] = []
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    para: List[str] = []

    def flush() -> None:
        if para:
            blocks.append(Block("para", text=" ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("<!--"):
            flush()
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        if stripped.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(Block("code", text="\n".join(code)))
            i += 1
            continue
        m = _HEADING.match(stripped)
        if m:
            flush()
            blocks.append(Block("heading", level=len(m.group(1)), text=m.group(2)))
            i += 1
            continue
        m = _IMAGE.match(stripped)
        if m:
            flush()
            blocks.append(Block("image", text=m.group("alt"), src=m.group("src")))
            i += 1
            continue
        if stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = _split_row(lines[i].strip())
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        for kind, pattern in (("bullets", _BULLET), ("numbers", _NUMBER)):
            if pattern.match(stripped):
                flush()
                items: List[str] = []
                while i < len(lines):
                    s = lines[i].strip()
                    m = pattern.match(s)
                    if m:
                        items.append(m.group(1))
                    elif s and lines[i][:1] in (" ", "\t") and items:
                        items[-1] += " " + s  # an item carried onto the next line
                    else:
                        break
                    i += 1
                blocks.append(Block(kind, items=items))
                break
        else:
            para.append(line)
            i += 1
    flush()
    return blocks


def _split_row(line: str) -> List[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells = re.split(r"(?<!\\)\|", line)
    return [c.strip().replace("\\|", "|") for c in cells]


_INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|`(?P<code>[^`]+)`|\[(?P<link>[^\]]+)\]\((?P<url>[^)\s]+)\)")


def inline(text: str) -> List[Tuple[str, str, str]]:
    """Split a line into (text, style, url) runs. style is "", "bold",
    "code" or "link"."""
    out: List[Tuple[str, str, str]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], "", ""))
        if m.group("bold") is not None:
            # Code inside bold, like **`clipclaw`**, shows as bold text.
            out.append((m.group("bold").replace("`", ""), "bold", ""))
        elif m.group("code") is not None:
            out.append((m.group("code"), "code", ""))
        else:
            out.append((m.group("link"), "link", m.group("url")))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], "", ""))
    return out


def plain(text: str) -> str:
    """The text of a line without its Markdown marks."""
    return "".join(run for run, _, _ in inline(text))


def headings(blocks: List[Block]) -> List[Tuple[int, str]]:
    return [(b.level, plain(b.text)) for b in blocks if b.kind == "heading"]


# ------------------------------------------------------------------ window


class GuideWindow:
    """A window with the table of contents on the left and the guide on
    the right."""

    def __init__(self, root: tk.Misc, folder: Path, text: str) -> None:
        self.folder = folder
        self.images: List[tk.PhotoImage] = []
        self.marks: Dict[str, str] = {}
        self.links = 0
        self.win = tk.Toplevel(root)
        self.win.title("ClipClaw user guide")
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        # Screenshots are about 860 pixels wide. Show them half size on a
        # small screen so they never get cut off.
        self.half = sw < 1200
        width = min(1160, sw - 60)
        height = min(860, sh - 120)
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(640, 400)

        pane = ttk.PanedWindow(self.win, orient="horizontal")
        pane.pack(fill="both", expand=True)

        toc_frame = ttk.Frame(pane, padding=(6, 6, 0, 6))
        self.toc = ttk.Treeview(toc_frame, show="tree", selectmode="browse")
        toc_scroll = ttk.Scrollbar(toc_frame, command=self.toc.yview)
        self.toc["yscrollcommand"] = toc_scroll.set
        self.toc.pack(side="left", fill="both", expand=True)
        toc_scroll.pack(side="left", fill="y")
        pane.add(toc_frame, weight=0)

        body = ttk.Frame(pane, padding=(0, 6, 6, 6))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.text = tk.Text(
            body, wrap="word", padx=18, pady=10, borderwidth=0, highlightthickness=0,
            background="white", foreground="#1f2328", cursor="arrow",
        )
        scroll = ttk.Scrollbar(body, command=self.text.yview)
        self.text["yscrollcommand"] = scroll.set
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        pane.add(body, weight=1)

        self._styles()
        self._render(parse(text))
        self.text.configure(state="disabled")
        self.toc.bind("<<TreeviewSelect>>", self._jump)
        self.win.bind("<Escape>", lambda e: self.win.destroy())
        self.win.after(10, lambda: pane.sashpos(0, 290))

    def _styles(self) -> None:
        base = tkfont.nametofont("TkDefaultFont")
        size = abs(int(base.cget("size"))) or 10
        fam = base.cget("family")
        mono = tkfont.nametofont("TkFixedFont")
        self.fonts = {
            "body": tkfont.Font(family=fam, size=size + 1),
            "bold": tkfont.Font(family=fam, size=size + 1, weight="bold"),
            "h1": tkfont.Font(family=fam, size=size + 10, weight="bold"),
            "h2": tkfont.Font(family=fam, size=size + 6, weight="bold"),
            "h3": tkfont.Font(family=fam, size=size + 3, weight="bold"),
            "code": tkfont.Font(family=mono.cget("family"), size=size),
            "caption": tkfont.Font(family=fam, size=size, slant="italic"),
            "cell": tkfont.Font(family=fam, size=size),
            "cellbold": tkfont.Font(family=fam, size=size, weight="bold"),
        }
        t = self.text
        t.configure(font=self.fonts["body"], spacing1=2, spacing3=2)
        t.tag_configure("h1", font=self.fonts["h1"], spacing1=4, spacing3=10)
        t.tag_configure("h2", font=self.fonts["h2"], spacing1=22, spacing3=8)
        t.tag_configure("h3", font=self.fonts["h3"], spacing1=14, spacing3=4)
        t.tag_configure("para", spacing3=8)
        t.tag_configure("bold", font=self.fonts["bold"])
        t.tag_configure("code", font=self.fonts["code"], background="#eff1f3")
        t.tag_configure("codeblock", font=self.fonts["code"], background="#eff1f3",
                        lmargin1=12, lmargin2=12, spacing1=4, spacing3=4)
        t.tag_configure("item", lmargin1=12, lmargin2=36, tabs=(36,), spacing3=4)
        # The space after a list, table or code block.
        t.tag_configure("gap", font=tkfont.Font(family=fam, size=4))
        t.tag_configure("caption", font=self.fonts["caption"], foreground="#57606a", spacing3=14)
        t.tag_configure("image", spacing1=6)
        t.tag_configure("link", foreground="#0969da", underline=True)
        t.tag_bind("link", "<Enter>", lambda e: t.configure(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.configure(cursor="arrow"))

    def _runs(self, text: str, extra: Tuple[str, ...] = ()) -> None:
        for run, style, url in inline(text):
            tags = extra + ((style,) if style else ())
            if style == "link":
                self.links += 1
                tag = f"link{self.links}"
                self.text.tag_bind(tag, "<Button-1>", lambda e, u=url: webbrowser.open(u))
                tags += (tag,)
            self.text.insert("end", run, tags)

    def _render(self, blocks: List[Block]) -> None:
        t = self.text
        parent = ""
        for n, b in enumerate(blocks):
            if b.kind == "heading":
                mark = f"h{n}"
                t.mark_set(mark, "end-1c")
                t.mark_gravity(mark, "left")
                tag = f"h{min(b.level, 3)}"
                self._runs(b.text, (tag,))
                t.insert("end", "\n", (tag,))
                title = plain(b.text)
                if b.level == 2:
                    parent = self.toc.insert("", "end", iid=mark, text=title, open=True)
                elif b.level >= 3:
                    self.toc.insert(parent, "end", iid=mark, text=title)
                self.marks[mark] = title
            elif b.kind == "para":
                self._runs(b.text, ("para",))
                t.insert("end", "\n", ("para",))
            elif b.kind in ("bullets", "numbers"):
                for i, item in enumerate(b.items, 1):
                    t.insert("end", f"{i}.\t" if b.kind == "numbers" else "•\t", ("item",))
                    self._runs(item, ("item",))
                    t.insert("end", "\n", ("item",))
                t.insert("end", "\n", ("gap",))
            elif b.kind == "code":
                t.insert("end", b.text + "\n", ("codeblock",))
                t.insert("end", "\n", ("gap",))
            elif b.kind == "table":
                t.window_create("end", window=self._table(b.rows), padx=4, pady=4)
                t.insert("end", "\n")
                t.insert("end", "\n", ("gap",))
            elif b.kind == "image":
                self._image(b)

    def _table(self, rows: List[List[str]]) -> tk.Widget:
        frame = tk.Frame(self.text, background="#d0d7de")
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                code = cell.startswith("`") and cell.endswith("`")
                if r == 0:
                    font, bg = self.fonts["cellbold"], "#f6f8fa"
                else:
                    font, bg = (self.fonts["code"] if code else self.fonts["cell"]), "white"
                tk.Label(
                    frame, text=plain(cell), font=font, background=bg, anchor="w", justify="left",
                    wraplength=420, padx=8, pady=4,
                ).grid(row=r, column=c, sticky="nsew", padx=(0 if c else 1, 1), pady=(0 if r else 1, 1))
        return frame

    def _image(self, b: Block) -> None:
        path = (self.folder / b.src).resolve()
        try:
            img = tk.PhotoImage(master=self.text, file=str(path))
            if self.half:
                img = img.subsample(2)
        except (tk.TclError, OSError):
            self.text.insert("end", f"[Picture missing: {b.text}]\n", ("caption",))
            return
        self.images.append(img)
        self.text.image_create("end", image=img)
        self.text.insert("end", "\n", ("image",))
        if b.text:
            self.text.insert("end", b.text + "\n", ("caption",))

    def _jump(self, _event=None) -> None:
        sel = self.toc.selection()
        if sel:
            self.text.yview(sel[0])

    def show(self, heading: str) -> bool:
        """Scroll to the first heading with this title."""
        for mark, title in self.marks.items():
            if title == heading:
                self.text.yview(mark)
                return True
        return False


_open: Dict[int, GuideWindow] = {}


def open_guide(root: tk.Misc) -> Optional[GuideWindow]:
    """Open the guide, or bring it to the front if it's already open."""
    win = _open.get(id(root))
    if win and win.win.winfo_exists():
        win.win.deiconify()
        win.win.lift()
        win.win.focus_set()
        return win
    folder = guide_dir()
    text = guide_text()
    if not folder or text is None:
        messagebox.showerror("ClipClaw", "The user guide is missing from this copy of ClipClaw.")
        return None
    win = GuideWindow(root, folder, text)
    _open[id(root)] = win
    return win

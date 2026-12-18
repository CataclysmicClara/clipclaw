"""The user guide (docs/guide/guide.md) has to keep up with the window.

These tests fail when a button, tick box or choice in the window isn't
named in the guide, when the guide points at a picture that doesn't
exist, or when a picture has no scene in scripts/screenshots.py to
retake it.
"""

import ast
import re
from pathlib import Path

from clipclaw import guide
from clipclaw.settings import COOKIE_BROWSERS

REPO = Path(__file__).resolve().parents[1]
GUI = REPO / "src" / "clipclaw" / "gui.py"
GUIDE_DIR = REPO / "docs" / "guide"
GUIDE = GUIDE_DIR / "guide.md"
SCRIPT = REPO / "scripts" / "screenshots.py"

# Widgets whose text is something the user reads and presses.
WIDGETS = {"Button", "Checkbutton", "Radiobutton", "LabelFrame"}


def window_labels():
    """Every fixed label on a button, tick box, choice or box in gui.py,
    and the module constants that hold labels (like TOOLS_SHOW)."""
    tree = ast.parse(GUI.read_text(encoding="utf-8"))
    labels = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in WIDGETS:
            for kw in node.keywords:
                if kw.arg == "text" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    labels.add(kw.value.value)
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                name = getattr(target, "id", "")
                if name.endswith(("_SHOW", "_HIDE")) or name == "ORIGINAL_AUDIO":
                    labels.add(node.value.value)
    return labels


def guide_words() -> str:
    text = re.sub(r"[*`]", "", GUIDE.read_text(encoding="utf-8"))
    return re.sub(r"\s+", " ", text).lower()


def mentioned(label: str, words: str) -> bool:
    """A label counts as mentioned with or without its colon, its "..."
    or a note in brackets at the end, like "(faster)"."""
    label = label.strip().rstrip(":").strip()
    tries = [label, re.sub(r"\.\.\.$", "", label), re.sub(r"\s*\([^)]*\)$", "", label)]
    return any(t and t.lower() in words for t in tries)


def test_finds_the_window_labels():
    labels = window_labels()
    # A sanity check that the scan still works after gui.py changes.
    for expected in ("Guide", "Check for updates", "Convert to 1080p50 (MP4)", "Show tools and versions"):
        assert expected in labels
    assert len(labels) > 30


def test_every_option_is_in_the_guide():
    words = guide_words()
    missing = sorted(label for label in window_labels() if not mentioned(label, words))
    assert not missing, (
        "These labels from the window aren't in docs/guide/guide.md. "
        f"Describe them there, using the same words: {missing}"
    )


def test_every_cookie_browser_is_in_the_guide():
    words = guide_words()
    missing = [b for b in COOKIE_BROWSERS if b not in words]
    assert not missing, f"Add these browsers to the Use cookies from section: {missing}"


def _pictures():
    blocks = guide.parse(GUIDE.read_text(encoding="utf-8"))
    return [b.src for b in blocks if b.kind == "image"]


def test_every_picture_exists():
    missing = [src for src in _pictures() if not (GUIDE_DIR / src).is_file()]
    assert not missing, f"The guide points at pictures that don't exist: {missing}"


def test_no_unused_pictures():
    used = {(GUIDE_DIR / src).resolve() for src in _pictures()}
    spare = [p.name for p in (GUIDE_DIR / "screenshots").glob("*.png") if p.resolve() not in used]
    assert not spare, f"These pictures aren't in the guide. Use them or delete them: {spare}"


def test_every_picture_has_a_scene_to_retake_it():
    scenes = {
        node.name[len("shot_"):].replace("_", "-")
        for node in ast.walk(ast.parse(SCRIPT.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name.startswith("shot_")
    }
    names = {Path(src).stem for src in _pictures()}
    assert names <= scenes, f"Add a scene to scripts/screenshots.py for: {sorted(names - scenes)}"
    assert scenes <= names, f"These scenes make pictures the guide doesn't use: {sorted(scenes - names)}"


def test_guide_is_found_and_parses():
    assert guide.guide_dir() is not None
    blocks = guide.parse(guide.guide_text())
    titles = [t for _, t in guide.headings(blocks)]
    assert titles[0] == "ClipClaw user guide"
    # Downloading comes first, as the guide's readers asked.
    assert titles[1] == "Downloading step by step"
    assert "Opening this guide" in titles


def test_guide_is_bundled_in_the_package():
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert '"docs/guide" = "clipclaw/assets/guide"' in text


def test_parse_markdown():
    blocks = guide.parse(
        "# Title\n\nSome **bold** and `code`\ncarried on.\n\n"
        "1. One\n2. Two\n   more\n\n- A\n- B\n\n"
        "| a | b |\n|---|---|\n| `x` | y \\| z |\n\n"
        "![Alt text](screenshots/x.png)\n\n```\ncode line\n```\n"
    )
    kinds = [b.kind for b in blocks]
    assert kinds == ["heading", "para", "numbers", "bullets", "table", "image", "code"]
    assert blocks[1].text == "Some **bold** and `code` carried on."
    assert blocks[2].items == ["One", "Two more"]
    assert blocks[4].rows == [["a", "b"], ["`x`", "y | z"]]
    assert (blocks[5].text, blocks[5].src) == ("Alt text", "screenshots/x.png")
    assert blocks[6].text == "code line"
    assert guide.inline("a **b** `c` [d](https://e)") == [
        ("a ", "", ""), ("b", "bold", ""), (" ", "", ""), ("c", "code", ""), (" ", "", ""), ("d", "link", "https://e"),
    ]


def _sites_script():
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("supported_sites", REPO / "scripts" / "supported_sites.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


def test_sites_section_is_up_to_date():
    sites = _sites_script()
    text = GUIDE.read_text(encoding="utf-8")
    assert text == sites.guide_with_section(text, sites.load()), (
        "The guide's site list doesn't match scripts/supported_sites.txt. "
        "Run python scripts/supported_sites.py and commit the guide."
    )


def test_sites_section_comes_last():
    titles = [t for level, t in guide.headings(guide.parse(GUIDE.read_text(encoding="utf-8"))) if level == 2]
    assert titles[-1] == "Sites ClipClaw can download from"


def test_sites_list_has_no_repeats():
    sites = _sites_script()
    seen = {}
    for cat in sites.load():
        assert cat.intro, f"Category {cat.title!r} has no paragraph under its heading"
        for site in cat.sites:
            assert site not in seen, f"{site!r} is in both {seen[site]!r} and {cat.title!r}"
            seen[site] = cat.title

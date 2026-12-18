"""Write the "Sites ClipClaw can download from" section of the user guide.

    python scripts/supported_sites.py            # rewrite the section in docs/guide/guide.md
    python scripts/supported_sites.py --check    # list yt-dlp extractors the list leaves out

The sites and their categories live in scripts/supported_sites.txt. The
section is everything from its heading to the end of the guide, so it
has to stay the guide's last section.

--check needs yt-dlp installed (pip install yt-dlp). It prints every
working extractor that no line in supported_sites.txt names, apart from
the adult sites and the ones in SKIP. Add each one it prints to a
category, or to SKIP, then run the script again. Update LIST_DATE and
VERSIONS to the day and the versions you checked against.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

REPO = Path(__file__).resolve().parents[1]
GUIDE = REPO / "docs" / "guide" / "guide.md"
SITES = REPO / "scripts" / "supported_sites.txt"
HEADING = "## Sites ClipClaw can download from"

LIST_DATE = "18 December 2026"
VERSIONS = "yt-dlp 2026.12.12, gallery-dl 1.32.22, you-get 0.4.1743 and Instaloader 4.16.1"

# Extractors that aren't a site of their own (yt-dlp's generic and test
# extractors) or that --check's adult test misses.
SKIP = (
    "generic", "html5", "commonmistakes", "unicodebom", "testurl", "rtmp", "viewsource", "blob",
    "href.li", "hotstarprefix", "facebookredirecturl", "drm", "liability", "piracy", "video.google",
    "instagramios", "sangiininstruction", "cammodels", "manyvids", "pornhub", "redgifs", "soundgasm",
    "spankbang", "thisvid", "xhamster", "youporn", "iwara", "murrtube", "erocast", "eroprofile",
)


@dataclass
class Category:
    title: str
    intro: str = ""
    after: List[str] = field(default_factory=list)
    sites: List[str] = field(default_factory=list)
    names: List[str] = field(default_factory=list)  # extractor names, for --check


def load(path: Path = SITES) -> List[Category]:
    cats: List[Category] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("##"):
            continue
        if line.startswith("## "):
            cats.append(Category(line[3:].strip()))
        elif line.startswith("+>"):
            cats[-1].after.append(line[2:].strip())
        elif line.startswith(">"):
            cats[-1].intro = line[1:].strip()
        else:
            site, _, names = line.partition("|")
            cats[-1].sites.append(site.strip())
            cats[-1].names += [site.strip()] + [n.strip() for n in names.split(",") if n.strip()]
    return cats


def _sort_key(name: str) -> str:
    return re.sub(r"^[^0-9A-Za-z]+", "", name).casefold()


def section(cats: List[Category]) -> str:
    total = sum(len(c.sites) for c in cats)
    out = [
        HEADING,
        "",
        f"This list has about {total // 10 * 10:,} sites, sorted by what they mostly offer. "
        f"It was made on {LIST_DATE} from the lists that {VERSIONS} publish. "
        "Sites change their pages all the time and the tools change with them, so a site here can stop "
        "working for a while, and new sites get added. ClipClaw keeps the tools up to date (see "
        "[Keeping tools up to date](#keeping-tools-up-to-date)), so you get each fix as soon as it's out.",
        "",
        "- Sites with videos and sound go to yt-dlp. The picture, comic and image board sites go to gallery-dl. "
        "[Which tool gets each link](#which-tool-gets-each-link) explains the rest.",
        "- A site that isn't here may still work, so paste the link and try. yt-dlp finds videos on many pages "
        "it has no name for, and when it can't, gallery-dl gets a try.",
        "- Some sites need you to sign in or pay for a subscription. Sign in with your browser first, "
        "then use **Use cookies from**.",
        "- Some sites only play their videos in their own country.",
        f"- Sites that yt-dlp marked as broken on {LIST_DATE} are left out.",
        "- Adult sites aren't listed, though yt-dlp and gallery-dl support many of them.",
        "- For every site and every kind of page on it, see "
        "[yt-dlp's own list](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) and "
        "[gallery-dl's own list](https://github.com/mikf/gallery-dl/blob/master/docs/supportedsites.md).",
        "",
    ]
    for c in cats:
        out += [f"### {c.title}", ""]
        if c.intro:
            out += [c.intro, ""]
        out += [", ".join(sorted(set(c.sites), key=_sort_key)) + ".", ""]
        for para in c.after:
            out += [para, ""]
    return "\n".join(out).rstrip() + "\n"


def guide_with_section(guide: str, cats: List[Category]) -> str:
    start = guide.find("\n" + HEADING + "\n")
    head = guide if start < 0 else guide[: start + 1]
    return head.rstrip() + "\n\n" + section(cats)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def unlisted(cats: List[Category]) -> List[str]:
    """Working yt-dlp extractors that no site in the list covers."""
    from yt_dlp.extractor import gen_extractor_classes

    listed = {_norm(n) for c in cats for n in c.names} - {""}
    skip = {_norm(s) for s in SKIP}

    def covered(base: str) -> bool:
        b = _norm(base)
        return any(b == k or (len(k) >= 3 and b.startswith(k)) for k in listed | skip)

    found = {}
    for ie in gen_extractor_classes():
        if not ie.working():
            continue
        base = ie.IE_NAME.split(":")[0]
        if covered(base):
            continue
        try:
            adult = any((t.get("info_dict") or {}).get("age_limit") == 18 for t in ie.get_testcases(False))
        except Exception:
            adult = False
        if not adult:
            found.setdefault(base.lower(), base)
    return sorted(found.values(), key=str.casefold)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="list yt-dlp extractors the list leaves out")
    args = ap.parse_args()
    cats = load()
    if args.check:
        missing = unlisted(cats)
        for name in missing:
            print(name)
        print(f"{len(missing)} extractors aren't in {SITES.name}.", file=sys.stderr)
        return 1 if missing else 0
    text = GUIDE.read_text(encoding="utf-8")
    GUIDE.write_text(guide_with_section(text, cats), encoding="utf-8", newline="\n")
    print(f"Wrote {sum(len(c.sites) for c in cats)} sites in {len(cats)} categories to {GUIDE.relative_to(REPO)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

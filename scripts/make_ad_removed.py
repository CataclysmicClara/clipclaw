"""Draw the letters for the "Ad Removed" screen that stands in for an ad
break (src/clipclaw/adcard.py). Only needed to change its words or font:

    pip install pillow
    python scripts/make_ad_removed.py path/to/Inter-SemiBold.otf

Inter is free under the SIL Open Font License. The picture is an 8-bit
greyscale PNG with the letters side by side, white on black. A text chunk
called "letters" says where each one is: the letter itself, then its left
edge and width in pixels, for example "A0,98 d98,87".
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

OUT = Path(__file__).resolve().parents[1] / "src" / "clipclaw" / "assets" / "ad-removed.png"
LETTERS = sorted(set("Ad Removed Stream resumes at in block the whole recording 0123456789:") - {" "})
SIZE = 140


def main() -> None:
    font = ImageFont.truetype(sys.argv[1], SIZE)
    ascent, descent = font.getmetrics()
    widths = {c: round(font.getlength(c)) for c in [" ", *LETTERS]}
    im = Image.new("L", (sum(widths.values()), ascent + descent), 0)
    draw = ImageDraw.Draw(im)
    x, where = 0, []
    for c, w in widths.items():
        draw.text((x, 0), c, font=font, fill=255)
        where.append(f"{c}{x},{w}")
        x += w
    info = PngInfo()
    info.add_text("letters", " ".join(where[1:]) + " " + where[0])  # the space goes last
    im.save(OUT, pnginfo=info)
    print(OUT, im.size)


if __name__ == "__main__":
    main()

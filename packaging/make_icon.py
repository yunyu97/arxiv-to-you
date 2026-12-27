"""Makes the app icon from packaging/logo.png, plus the small interface marks. Run after changing the logo."""
from pathlib import Path

from PIL import Image, ImageDraw

here = Path(__file__).resolve().parent
out = here.parent / "arxivtoyou/assets"
logo = Image.open(here / "logo.png").convert("RGBA")
side = max(logo.size)                            # icons are square: extend the logo's own background
img = Image.new("RGBA", (side, side), logo.getpixel((3, 3)))
img.paste(logo, ((side - logo.width) // 2, (side - logo.height) // 2))
img.resize((512, 512), Image.LANCZOS).save(out / "icon.png")
img.save(out / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
for name, col in (("light", "#55616d"), ("dark", "#a6b2be")):      # drop-down arrows
    a = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(a).line([(24, 52), (80, 108), (136, 52)], fill=col, width=20, joint="curve")
    a.resize((40, 40), Image.LANCZOS).save(out / f"arrow-{name}.png")
for name, col in (("light", "#ffffff"), ("dark", "#0d1b28")):      # check marks
    a = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(a).line([(30, 84), (66, 120), (130, 44)], fill=col, width=22, joint="curve")
    a.resize((40, 40), Image.LANCZOS).save(out / f"tick-{name}.png")

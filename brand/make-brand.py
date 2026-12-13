"""Smart Lab's mark: a white Erlenmeyer flask holding three lines of code, on flame orange.
Writes every size from one drawing: brand PNGs, web favicons, the SVG, and an Android vector drawable."""
from pathlib import Path

from PIL import Image, ImageDraw

ORANGE, INK, WHITE = "#FF6A2B", "#0D0E10", "#FFFFFF"
HERE = Path(__file__).parent
ROOT = HERE.parent

# geometry on a 1024 grid
FLASK = [(424, 188), (600, 188), (600, 436), (800, 796), (800, 812), (782, 840), (242, 840), (224, 812), (224, 796), (424, 436)]
RIM = (388, 160, 636, 216)
BARS = [(318, 640, 560), (318, 704, 670), (318, 768, 500)]   # x, y, x_end of three "lines of code"
BAR_H = 34


def draw(size: int, bg: bool = True, radius: float = 0.22) -> Image.Image:
    s = 4 * size
    k = s / 1024
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if bg:
        d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * radius), fill=ORANGE)
    d.polygon([(x * k, y * k) for x, y in FLASK], fill=WHITE)
    d.rounded_rectangle([v * k for v in RIM], radius=int(26 * k), fill=WHITE)
    for x, y, xe in BARS:
        d.rounded_rectangle((x * k, (y - BAR_H / 2) * k, xe * k, (y + BAR_H / 2) * k), radius=int(BAR_H / 2 * k), fill=INK)
    return img.resize((size, size), Image.LANCZOS)


def svg() -> str:
    pts = " ".join(f"{x},{y}" for x, y in FLASK)
    bars = "".join(f'<rect x="{x}" y="{y - BAR_H // 2}" width="{xe - x}" height="{BAR_H}" rx="{BAR_H // 2}" fill="{INK}"/>'
                   for x, y, xe in BARS)
    x0, y0, x1, y1 = RIM
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">'
            f'<rect width="1024" height="1024" rx="225" fill="{ORANGE}"/><polygon points="{pts}" fill="{WHITE}"/>'
            f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="26" fill="{WHITE}"/>{bars}</svg>\n')


def android_vector() -> str:
    """Adaptive-icon foreground: the mark inside the 72dp safe zone of a 108dp canvas."""
    k, off = 72 / 1024 * 0.82, 18 + 72 * 0.09
    def p(x, y):
        return f"{off + x * k:.2f},{off + y * k:.2f}"
    flask = "M" + " L".join(p(x, y) for x, y in FLASK) + " Z"
    x0, y0, x1, y1 = RIM
    rim = f"M{p(x0, y0)} L{p(x1, y0)} L{p(x1, y1)} L{p(x0, y1)} Z"
    bars = "".join(f'<path android:fillColor="{INK}" android:pathData="M{p(x, y - BAR_H / 2)} L{p(xe, y - BAR_H / 2)} '
                   f'L{p(xe, y + BAR_H / 2)} L{p(x, y + BAR_H / 2)} Z"/>' for x, y, xe in BARS)
    return ('<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" '
            'android:viewportWidth="108" android:viewportHeight="108">'
            f'<path android:fillColor="{WHITE}" android:pathData="{flask}"/>'
            f'<path android:fillColor="{WHITE}" android:pathData="{rim}"/>{bars}</vector>\n')


if __name__ == "__main__":
    draw(1024).save(HERE / "smartlab-icon-1024.png")
    draw(512, bg=False).save(HERE / "smartlab-mark-512.png")
    (HERE / "smartlab-icon.svg").write_text(svg())
    (HERE / "ic_launcher_foreground.xml").write_text(android_vector())
    for web in (ROOT / "smartlab_server/web/app", ROOT / "smartlab_server/web/landing"):
        web.mkdir(parents=True, exist_ok=True)
        draw(256).save(web / "icon-256.png")
        draw(180, radius=0).save(web / "apple-touch-icon.png")
        draw(64).save(web / "favicon.png")
        (web / "icon.svg").write_text(svg())
    print("brand written")

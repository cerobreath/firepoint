import base64
import io
import os
from dataclasses import dataclass
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent

FONT_DIRS = [Path(p).expanduser() for p in os.environ.get("FONT_DIRS", "~/.local/share/fonts:/usr/share/fonts:/usr/local/share/fonts").split(":")]
FONTS = {
    "eu": ("e-Ukraine-Regular.otf", 400),
    "euh": ("e-UkraineHead-Medium.otf", 500),
    "euhb": ("e-UkraineHead-Bold.otf", 700),
    "mono": ("JetBrainsMonoNerdFont-Regular.ttf", 400),
}
FALLBACK = {
    "eu": "system-ui,sans-serif",
    "euh": "system-ui,sans-serif",
    "euhb": "system-ui,sans-serif",
    "mono": "ui-monospace,monospace",
}
REDUCED = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"

MARK = (
    "M14 19.5125L6.069 6.3105C8.46419 4.87147 11.2058 4.11123 14 4.11123C16.7942 4.11123 19.5358 4.87147 21.931 6.3105"
    "L14 19.5125ZM14 7.0875L16.625 9.7125L14 12.3375L11.375 9.7125L14 7.0875Z"
)
MARK_DOT = (14, 22.4875, 1.4)


@dataclass(frozen=True)
class Theme:
    ink: str
    muted: str
    faint: str
    hair: str


THEMES = {
    "dark": Theme(ink="#E6DCC3", muted="#A8A090", faint="#4A463C", hair="#34312A"),
    "light": Theme(ink="#1A1914", muted="#5C584D", faint="#BDB6A4", hair="#D3CCBA"),
}


def find_font(file: str) -> Path:
    for directory in FONT_DIRS:
        for candidate in directory.rglob(file) if directory.is_dir() else ():
            return candidate
    raise FileNotFoundError(f"{file} not found in FONT_DIRS")


def font_face(key: str, chars: str) -> str:
    file, weight = FONTS[key]
    font = TTFont(find_font(file))
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["kern", "liga", "tnum"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(text=chars)
    subsetter.subset(font)
    buffer = io.BytesIO()
    font.flavor = "woff2"
    font.save(buffer)
    data = base64.b64encode(buffer.getvalue()).decode()
    return f"@font-face{{font-family:'{key}';src:url(data:font/woff2;base64,{data}) format('woff2');font-weight:{weight}}}"


class Canvas:
    def __init__(self, width: float, height: float, label: str, animated: bool = True):
        self.width, self.height, self.label, self.animated = width, height, label, animated
        self.parts: list[str] = []
        self.styles: list[str] = []
        self.used: dict[str, str] = {}

    def add(self, markup: str) -> None:
        self.parts.append(markup)

    def css(self, rules: str) -> None:
        self.styles.append(rules)

    def text(self, x, y, value, size, fill, font="eu", anchor="start", cls=None, extra=""):
        self.used[font] = self.used.get(font, "") + value
        klass = f' class="{cls}"' if cls else ""
        escaped = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.add(
            f'<text{klass} x="{x}" y="{y}" font-family="\'{font}\',{FALLBACK[font]}" font-size="{size}" '
            f'fill="{fill}" text-anchor="{anchor}"{extra}>{escaped}</text>'
        )

    def brackets(self, x, y, w, h, colour, arm=10, weight=1.5, cls=None):
        klass = f' class="{cls}"' if cls else ""
        d = (
            f"M{x} {y + arm} V{y} H{x + arm} M{x + w - arm} {y} H{x + w} V{y + arm} "
            f"M{x + w} {y + h - arm} V{y + h} H{x + w - arm} M{x + arm} {y + h} H{x} V{y + h - arm}"
        )
        self.add(f'<path{klass} d="{d}" stroke="{colour}" stroke-width="{weight}"/>')

    def render(self) -> str:
        faces = "".join(font_face(key, "".join(sorted(set(chars)))) for key, chars in self.used.items())
        motion = REDUCED if self.animated else ""
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" width="{self.width}" '
            f'height="{self.height}" fill="none" role="img" aria-label="{self.label}">\n<title>{self.label}</title>\n'
            f"<style>{faces}{''.join(self.styles)}{motion}</style>\n" + "\n".join(self.parts) + "\n</svg>\n"
        )


def logo(t: Theme) -> str:
    c = Canvas(300, 64, "Fire Point", animated=False)
    c.add(f'<g transform="translate(0 2) scale(2.15)"><path d="{MARK}" fill="{t.ink}" fill-rule="evenodd"/>')
    c.add(f'<circle cx="{MARK_DOT[0]}" cy="{MARK_DOT[1]}" r="{MARK_DOT[2]}" fill="{t.ink}"/></g>')
    c.text(70, 44, "Fire Point", 34, t.ink, font="euhb")
    return c.render()


def card(c: Canvas, t: Theme, x, y, w, h, title, lines, tag=None):
    c.add(f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{w - 1}" height="{h - 1}" stroke="{t.hair}"/>')
    c.brackets(x + 0.75, y + 0.75, w - 1.5, h - 1.5, t.ink, arm=8, weight=1.5)
    c.text(x + 18, y + 38, title, 16, t.ink, font="euh")
    if tag:
        c.text(x + w - 14, y + 19, tag, 10.5, t.muted, font="mono", anchor="end")
    for i, line in enumerate(lines):
        c.text(x + 18, y + 63 + 19 * i, line, 13, t.muted)


def arrow_head(c: Canvas, t: Theme, x, y, direction):
    shapes = {
        "right": f"M{x} {y} l-7 -4 v8 z",
        "up": f"M{x} {y} l-4 7 h8 z",
        "down": f"M{x} {y} l-4 -7 h8 z",
    }
    c.add(f'<path d="{shapes[direction]}" fill="{t.ink}"/>')


def pipeline(t: Theme) -> str:
    c = Canvas(
        880,
        318,
        "How Fire Point works: Copernicus screening of Sentinel-1, Sentinel-2, Sentinel-3 and OpenStreetMap access "
        "routes and a Raspberry Pi 5 thermal node both feed one ranked inspection queue at the ground station; "
        "the node keeps an offline outbox and syncs when the link returns; an operator confirms or rejects every item",
    )
    c.css(
        ".flow{stroke-dasharray:4 6;animation:flow 1.2s linear infinite}@keyframes flow{to{stroke-dashoffset:-20}}"
        ".hold{animation:hold 6s steps(1) infinite}@keyframes hold{0%,40%{opacity:.25}41%,100%{opacity:1}}"
        ".blip{animation:blip 6s ease-out infinite}@keyframes blip{0%,8%{opacity:0}12%{opacity:1}60%,100%{opacity:0}}"
    )
    w, h, gap = 264, 104, 44
    xs = [i * (w + gap) for i in range(3)]
    row2 = 206
    card(c, t, xs[0], 0, w, h, "Satellite screening", ["Sentinel-1 radar, Sentinel-2 fire", "and roads, Sentinel-3 FRP"], "Copernicus")
    card(c, t, xs[1], 0, w, h, "One inspection queue", ["Fused and ranked, each item", "with position uncertainty"], "ground")
    card(c, t, xs[2], 0, w, h, "Operator decides", ["Confirms or rejects, grades", "routes, all in a hash chain"], "audit")
    card(c, t, xs[0], row2, w, h, "Thermal node", ["Raspberry Pi 5 and Kurbas-640", "detects on board at 10 fps"], "Pi 5")
    card(c, t, xs[1], row2, w, h, "Offline outbox", ["Keeps detecting offline,", "syncs when the link returns"], "SQLite")
    for i in range(2):
        c.add(f'<line class="flow" x1="{xs[i] + w}" y1="{h / 2}" x2="{xs[i + 1] - 6}" y2="{h / 2}" stroke="{t.ink}" stroke-width="1.2"/>')
        arrow_head(c, t, xs[i + 1], h / 2, "right")
    c.add(f'<line class="flow" x1="{xs[0] + w}" y1="{row2 + h / 2}" x2="{xs[1] - 6}" y2="{row2 + h / 2}" stroke="{t.ink}" stroke-width="1.2"/>')
    arrow_head(c, t, xs[1], row2 + h / 2, "right")
    mid = xs[1] + w / 2
    c.add(f'<line class="flow hold" x1="{mid}" y1="{row2}" x2="{mid}" y2="{h + 6}" stroke="{t.ink}" stroke-width="1.2"/>')
    arrow_head(c, t, mid, h, "up")
    c.text(mid + 12, (h + row2) / 2 + 4, "evidence batch, idempotent", 12, t.muted, font="mono")
    hx, hy = xs[0] + w - 24, row2 + 40
    c.add(f'<rect class="blip" x="{hx - 7}" y="{hy - 7}" width="14" height="14" stroke="{t.ink}" stroke-width="1.5"/>')
    return c.render()


def detector(t: Theme) -> str:
    rows = [
        ("Alerts on static scenes, per 10 min", 22.3, 10.2, 2, "≤ 2"),
        ("Alerts during camera motion", 68, 18, 0, "0"),
        ("Alerts in quiet segments", 63, 34, 0, "0"),
    ]
    c = Canvas(
        880,
        262,
        "Thermal detector before and after the rework, replayed on 60.6 minutes of recorded bench footage: alerts on "
        "static scenes per 10 minutes fell from 22.3 to 10.2 against a target of 2; alerts during camera motion fell "
        "from 68 to 18 and alerts in quiet segments from 63 to 34, both against a target of 0",
    )
    c.css(
        ".after{transform-box:fill-box;transform-origin:left;animation:shrink 5s ease-in-out infinite alternate}"
        "@keyframes shrink{0%,20%{transform:scaleX(var(--from))}80%,100%{transform:scaleX(1)}}"
    )
    c.text(0, 20, "Thermal detector, before and after", 17, t.ink, font="euh")
    c.text(0, 42, "Replay of 60.6 min of static footage and 423 s of camera motion, scored by eval/", 13, t.muted)
    bar_x, bar_w, top = 300, 440, 74
    for i, (name, before, after, target, target_label) in enumerate(rows):
        scale = bar_w / before
        y = top + i * 54
        c.text(0, y + 18, name, 14, t.ink)
        c.add(f'<rect x="{bar_x}" y="{y + 4}" width="{before * scale:.1f}" height="8" fill="{t.faint}"/>')
        c.add(f'<rect class="after" style="--from:{before / after:.3f}" x="{bar_x}" y="{y + 16}" width="{after * scale:.1f}" height="8" fill="{t.ink}"/>')
        c.text(bar_x + bar_w + 14, y + 13, f"{before:g}", 12, t.muted, font="mono")
        c.text(bar_x + bar_w + 14, y + 25, f"{after:g}", 12, t.ink, font="mono")
        tx = bar_x + target * scale
        c.add(f'<line x1="{tx}" y1="{y}" x2="{tx}" y2="{y + 28}" stroke="{t.ink}" stroke-width="1.5" stroke-dasharray="2 2"/>')
        c.text(tx + 6, y - 2, target_label, 11, t.muted, font="mono")
    legend_y = top + len(rows) * 54 + 14
    c.add(f'<rect x="{bar_x}" y="{legend_y - 8}" width="14" height="8" fill="{t.faint}"/>')
    c.text(bar_x + 22, legend_y, "before", 12, t.muted)
    c.add(f'<rect x="{bar_x + 90}" y="{legend_y - 8}" width="14" height="8" fill="{t.ink}"/>')
    c.text(bar_x + 112, legend_y, "after", 12, t.muted)
    c.add(f'<line x1="{bar_x + 180}" y1="{legend_y - 10}" x2="{bar_x + 180}" y2="{legend_y + 2}" stroke="{t.ink}" stroke-width="1.5" stroke-dasharray="2 2"/>')
    c.text(bar_x + 190, legend_y, "target", 12, t.muted)
    return c.render()


def offline(t: Theme) -> str:
    c = Canvas(
        880,
        200,
        "The live offline test on the Raspberry Pi 5: every outbound link was cut for 180 seconds; a person crossing "
        "the view 17 seconds in was detected and queued on the node; the link returned at 180 seconds and the item "
        "reached the ground station 18 seconds later with its original observation time",
    )
    left, right, axis = 40, 840, 150
    span = 220
    px = lambda s: left + (right - left) * s / span
    c.css(
        ".cursor{animation:cursor 8s linear infinite}@keyframes cursor{from{transform:translateX(0)}to{transform:translateX(800px)}}"
        ".q{animation:q 8s steps(1) infinite}@keyframes q{0%,7%{opacity:0}7.8%,90%{opacity:1}90.1%,100%{opacity:0}}"
        ".g{animation:g 8s steps(1) infinite}@keyframes g{0%,89%{opacity:0}90%,100%{opacity:1}}"
    )
    c.text(0, 20, "Cut the link, keep detecting", 17, t.ink, font="euh")
    c.text(0, 42, "Live test on the Pi 5, all outbound traffic dropped with nftables for 3 minutes", 13, t.muted)
    c.add(f'<line x1="{left}" y1="{axis}" x2="{right}" y2="{axis}" stroke="{t.hair}" stroke-width="1"/>')
    c.add(f'<rect x="{px(0)}" y="{axis - 52}" width="{px(180) - px(0)}" height="52" fill="{t.faint}" fill-opacity="0.35"/>')
    c.brackets(px(0), axis - 52, px(180) - px(0), 52, t.ink, arm=8, weight=1.2)
    c.text(px(0) + 12, axis - 32, "link down", 13, t.ink)
    for s, label in [(0, "0 s"), (17, "17 s"), (180, "180 s"), (198, "198 s")]:
        c.add(f'<line x1="{px(s)}" y1="{axis}" x2="{px(s)}" y2="{axis + 6}" stroke="{t.muted}"/>')
        c.text(px(s), axis + 22, label, 12, t.muted, font="mono", anchor="middle")
    c.add(f'<rect x="{px(17) - 6}" y="{axis - 18}" width="12" height="12" stroke="{t.ink}" stroke-width="1.5"/>')
    c.text(px(17) + 12, axis - 8, "person detected, queued on the node", 12, t.ink, cls="q")
    c.add(f'<rect class="g" x="{px(198) - 6}" y="{axis - 18}" width="12" height="12" fill="{t.ink}"/>')
    c.text(px(198) - 12, axis - 64, "on the ground station,", 12, t.ink, anchor="end", cls="g")
    c.text(px(198) - 12, axis - 48 + 0, "original time kept", 12, t.ink, anchor="end", cls="g")
    c.add(f'<line class="cursor" x1="{left}" y1="{axis - 70}" x2="{left}" y2="{axis + 6}" stroke="{t.ink}" stroke-width="1"/>')
    return c.render()


def main() -> None:
    for name, palette in THEMES.items():
        for figure, build in {"pipeline": pipeline, "detector": detector, "offline": offline, "logo": logo}.items():
            (HERE / f"{figure}-{name}.svg").write_text(build(palette), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Slide-urile de recap ca imagini PNG, gata de postat pe Instagram.

Doua formate:
  - "post":  1080x1350 (4:5, formatul de carusel din feed)
  - "story": 1080x1920 (9:16) — acelasi panou 4:5 centrat; sus si jos
    raman margini libere, unde Instagram oricum pune bara de profil si
    caseta de raspuns.

Desenam la scara 2x si micsoram la final: Pillow nu face antialiasing la
linii si poligoane, iar supersampling-ul le netezeste. Fonturile (Archivo,
IBM Plex — aceleasi ca in aplicatie) sunt in fonts/, licenta OFL.
"""
import io
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .stats import LUNI, fmt_dec, fmt_hm, fmt_int

W, H = 1080, 1350           # panoul de baza (post 4:5)
STORY_H = 1920
S = 2                       # factorul de supersampling
M = 84                      # marginea laterala

PAPER = (237, 239, 232)
CARD = (247, 248, 243)
INK = (34, 51, 44)
INK_SOFT = (72, 88, 79)
LINE = (201, 206, 192)
BLAZE = (193, 48, 31)
BLUE = (31, 78, 156)
AMBER = (217, 138, 0)
WHITE = (255, 255, 255)

FONT_DIR = Path(__file__).parent / "fonts"


@lru_cache(maxsize=64)
def _font(name, size):
    return ImageFont.truetype(str(FONT_DIR / f"{name}.ttf"), int(size * S))


def display(size):
    return _font("Archivo-ExtraBold", size)


def display_semi(size):
    return _font("Archivo-SemiBold", size)


def sans(size):
    return _font("IBMPlexSans-Medium", size)


def mono(size):
    return _font("IBMPlexMono-Medium", size)


def mono_reg(size):
    return _font("IBMPlexMono-Regular", size)


class Canvas:
    """ImageDraw cu coordonate in spatiul 1080 px; inmultirea cu S e aici."""

    def __init__(self):
        self.img = Image.new("RGB", (W * S, H * S), PAPER)
        self.d = ImageDraw.Draw(self.img)

    # --- forme ---
    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=0):
        self.d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=fill,
                         outline=outline, width=int(width * S))

    def line(self, pts, fill=INK, width=2):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill,
                    width=max(1, int(width * S)), joint="curve")

    def poly(self, pts, fill=None, outline=None, width=0):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill,
                       outline=outline, width=int(width * S))

    # --- text ---
    def width(self, text, font, tracking=0):
        if not text:
            return 0
        if tracking:
            return (sum(font.getlength(ch) for ch in text) / S
                    + tracking * (len(text) - 1))
        return font.getlength(text) / S

    def text(self, x, y, text, font, fill=INK, anchor="ls", tracking=0):
        """Text cu baseline la y. tracking = spatiere suplimentara intre litere (px)."""
        if not tracking:
            self.d.text((x * S, y * S), text, font=font, fill=fill, anchor=anchor)
            return
        total = self.width(text, font, tracking)
        if anchor[0] == "m":
            x -= total / 2
        elif anchor[0] == "r":
            x -= total
        for ch in text:
            self.d.text((x * S, y * S), ch, font=font, fill=fill, anchor="l" + anchor[1])
            x += font.getlength(ch) / S + tracking

    def label(self, x, y, text, fill=INK_SOFT, size=22, anchor="ls"):
        """Eticheta mica cu majuscule spatiate, ca .k din statbar-ul aplicatiei."""
        self.text(x, y, text.upper(), display_semi(size), fill=fill,
                  anchor=anchor, tracking=size * 0.12)

    def fit(self, text, maker, size, max_w, min_size=12):
        """Cel mai mare font (<= size) la care textul incape in max_w."""
        while size > min_size and self.width(text, maker(size)) > max_w:
            size -= 2
        return maker(size)

    def ellipsize(self, text, font, max_w):
        if self.width(text, font) <= max_w:
            return text
        while text and self.width(text + "…", font) > max_w:
            text = text[:-1]
        return text.rstrip() + "…"

    def wrap(self, text, font, max_w, max_lines=3):
        words, lines, cur = text.split(), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if self.width(trial, font) <= max_w:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = self.ellipsize(lines[-1] + " …", font, max_w)
        return lines

    def final(self):
        return self.img.resize((W, H), Image.LANCZOS)


# ---------- elemente comune ----------

def _blaze(c, x, y, size, color=BLAZE):
    """Marcajul turistic: patrat alb cu banda colorata — logo-ul aplicatiei."""
    c.rect(x, y, x + size, y + size, fill=WHITE, outline=INK, width=max(2, size / 16))
    bw = size * 0.3
    c.rect(x + (size - bw) / 2, y + 1, x + (size + bw) / 2, y + size - 1, fill=color)


def _chrome(c, period, idx, total):
    _blaze(c, M, 62, 40)
    c.text(M + 58, 96, "CARNET DE MUNTE", display(30), tracking=1.5)
    c.text(W - M, 96, period, mono(28), fill=INK, anchor="rs")
    c.rect(M, 124, W - M, 128, fill=INK)
    c.text(W - M, H - 56, f"{idx:02d} / {total:02d}", mono_reg(22),
           fill=INK_SOFT, anchor="rs")
    c.rect(M, H - 92, W - M, H - 90, fill=INK)


def _delta(c, x, y, pct, prev_label, anchor="ls", size=26):
    if pct is None:
        return
    sign = "+" if pct >= 0 else "−"
    col = INK if pct >= 0 else BLAZE
    c.text(x, y, f"{sign}{abs(pct)}% față de {prev_label}", mono(size),
           fill=col, anchor=anchor)


def _profile_pts(trail, x0, y0, x1, y1):
    prof = trail.profile if trail is not None else None
    es = (prof or {}).get("e") or []
    if len(es) < 2:
        return None
    lo, hi = min(es), max(es)
    span = (hi - lo) or 1
    n = len(es)
    return [(x0 + i * (x1 - x0) / (n - 1), y1 - (e - lo) * (y1 - y0) / span)
            for i, e in enumerate(es)]


def _spark(c, trail, x0, y0, x1, y1, color=INK):
    pts = _profile_pts(trail, x0, y0, x1, y1)
    if not pts:
        return
    c.poly([(x0, y1)] + pts + [(x1, y1)], fill=(222, 226, 216))
    c.line(pts, fill=color, width=3)


def _track_shape(track, x0, y0, w, h):
    """Proiecteaza un traseu [[lat,lng],...] in cutia data, pastrand proportiile."""
    if len(track) < 2:
        return None
    lats = [p[0] for p in track]
    lngs = [p[1] for p in track]
    k = math.cos(math.radians(sum(lats) / len(lats)))
    xs = [lng * k for lng in lngs]
    ys = lats
    bw = (max(xs) - min(xs)) or 1e-9
    bh = (max(ys) - min(ys)) or 1e-9
    sc = min(w / bw, h / bh)
    ox = x0 + (w - bw * sc) / 2
    oy = y0 + (h - bh * sc) / 2
    return [(ox + (x - min(xs)) * sc, oy + (max(ys) - y) * sc) for x, y in zip(xs, ys)]


def _date(d):
    return f"{d.day} {LUNI[d.month - 1]} {d.year}"


def _bars(c, x0, y0, x1, y1, values, labels, hi_idx=None, value_fmt=None):
    n = len(values)
    if not n:
        return
    vmax = max(values) or 1
    gap = 10 if n > 6 else 22
    bw = (x1 - x0 - gap * (n - 1)) / n
    base = y1 - 40
    for i, v in enumerate(values):
        bx = x0 + i * (bw + gap)
        bh = (base - y0 - 40) * v / vmax
        col = BLAZE if i == hi_idx else INK
        if v:
            c.rect(bx, base - bh, bx + bw, base, fill=col)
        else:
            c.rect(bx, base - 3, bx + bw, base, fill=LINE)
        c.text(bx + bw / 2, y1, labels[i], mono_reg(20 if n > 6 else 24),
               fill=INK if i == hi_idx else INK_SOFT, anchor="ms")
        if i == hi_idx and value_fmt:
            c.text(bx + bw / 2, base - bh - 12, value_fmt(v), mono(22), fill=BLAZE, anchor="ms")
    c.rect(x0, base, x1, base + 2, fill=INK)


# ---------- slide-urile ----------

def slide_cover(c, s, ctx):
    big = ctx["period"]
    font = c.fit(big, display, 300 if big.isdigit() else 210, W - 2 * M)
    c.text(M - 6, 410, big, font, fill=INK)
    c.text(M, 492, ctx["subtitle"], display(64), fill=BLAZE, tracking=2)

    # mozaicul turelor — fiecare traseu in celula lui, ca o colectie
    tracks = [t for t in s["tracks"] if len(t) > 1][-48:]
    box_x0, box_y0, box_x1, box_y1 = M, 550, W - M, 1050
    if tracks:
        n = len(tracks)
        bw, bh = box_x1 - box_x0, box_y1 - box_y0
        cols = max(1, math.ceil(math.sqrt(n * bw / bh)))
        rows = math.ceil(n / cols)
        cell = min(bw / cols, bh / rows)
        pad = cell * 0.14
        gx = box_x0 + (bw - cols * cell) / 2
        gy = box_y0 + (bh - rows * cell) / 2
        lw = max(2.0, min(5.0, cell / 45))
        for i, tr in enumerate(tracks):
            cx, cy = gx + (i % cols) * cell, gy + (i // cols) * cell
            pts = _track_shape(tr, cx + pad, cy + pad, cell - 2 * pad, cell - 2 * pad)
            if pts:
                c.line(pts, fill=INK, width=lw)
                c.d.ellipse([(pts[0][0] - lw * 1.3) * S, (pts[0][1] - lw * 1.3) * S,
                             (pts[0][0] + lw * 1.3) * S, (pts[0][1] + lw * 1.3) * S],
                            fill=BLAZE)

    # bara de statistici, ca pe pagina turei
    y0, y1 = 1100, 1228
    c.rect(M, y0, W - M, y1, fill=CARD, outline=INK, width=4)
    cells = [("ture", fmt_int(s["count"])), ("km", fmt_int(s["km"])),
             ("m urcare", fmt_int(s["ascent"]))]
    cw = (W - 2 * M) / 3
    for i, (k, v) in enumerate(cells):
        x = M + i * cw
        if i:
            c.rect(x - 1, y0 + 4, x + 1, y1 - 4, fill=LINE)
        c.label(x + 26, y0 + 40, k, size=20)
        c.text(x + 26, y0 + 104, v, c.fit(v, mono, 56, cw - 52), fill=INK)


def slide_elevation(c, s, ctx):
    c.label(M, 230, "Urcare totală")
    num = f"{fmt_int(s['ascent'])} m"
    c.text(M - 6, 380, num, c.fit(num, display, 170, W - 2 * M))
    ev = s["everest"]
    ev_txt = f"= {fmt_dec(ev)} × Everest" if ev >= 0.1 else f"= {round(ev * 100)}% din Everest"
    c.text(M, 470, ev_txt, c.fit(ev_txt, display, 74, W - 2 * M), fill=BLAZE)

    # muntii: cate un Everest plin pentru fiecare intreg, ultimul umplut partial
    k = min(10, max(1, math.ceil(ev)))
    base, top = 960, 560
    gap = 14
    tw = min(300, (W - 2 * M - gap * (k - 1)) / k)
    th = min(base - top, tw * 1.15)
    total_w = k * tw + (k - 1) * gap
    x = (W - total_w) / 2
    for i in range(k):
        frac = max(0.0, min(1.0, ev - i)) if ev <= 10 else 1.0
        tri = [(x, base), (x + tw / 2, base - th), (x + tw, base)]
        c.poly(tri, fill=CARD, outline=INK, width=3)
        if frac >= 0.999:
            c.poly(tri, fill=INK)
        elif frac > 0:
            # umplere de jos in sus pana la fractiunea din inaltime: la nivelul
            # yl, flancurile sunt la (tw/2)*frac de margini
            yl = base - th * frac
            inset = tw / 2 * frac
            c.poly([(x, base), (x + inset, yl), (x + tw - inset, yl), (x + tw, base)],
                   fill=INK)
            c.poly(tri, outline=INK, width=3)
        # zapada pe varf, doar la muntii plini
        if frac >= 0.999:
            sw = tw * 0.16
            c.poly([(x + tw / 2 - sw, base - th + th * 0.16 * 2),
                    (x + tw / 2, base - th), (x + tw / 2 + sw, base - th + th * 0.32)],
                   fill=WHITE)
        if ev <= 10:
            lab = "1" if frac >= 0.999 else fmt_dec(frac)
            c.text(x + tw / 2, base + 44, f"{i + 1}" if frac >= 0.999 else lab,
                   mono(26), fill=INK if frac >= 0.999 else BLAZE, anchor="ms")
        x += tw + gap
    c.rect(M, base, W - M, base + 3, fill=INK)
    c.text(W / 2, base + 96, "fiecare munte = Everest, 8 849 m", mono_reg(24),
           fill=INK_SOFT, anchor="ms")
    if ev > 10:
        c.text(W / 2, base + 134, f"(desenați doar 10 din {fmt_dec(ev)})", mono_reg(22),
               fill=INK_SOFT, anchor="ms")

    y = 1150
    c.text(M, y, f"sau {fmt_dec(s['moldoveanu'])} × Moldoveanu", sans(34))
    c.text(M, y + 52, f"↓ {fmt_int(s['descent'])} m coborâre", sans(30), fill=INK_SOFT)
    if s["delta"]:
        _delta(c, W - M, y + 52, s["delta"]["ascent"], ctx["prev_label"], anchor="rs")


def slide_distance(c, s, ctx):
    col_w = (W - 2 * M) / 2
    # km
    c.label(M, 230, "Kilometri pe jos")
    v = fmt_dec(s["km"]) if s["km"] < 100 else fmt_int(s["km"])
    c.text(M - 4, 356, v, c.fit(v, display, 140, col_w - 10))
    c.text(M, 400, f"≈ {fmt_dec(s['marathons'])} maratoane", sans(30), fill=BLAZE)
    if s["delta"]:
        _delta(c, M, 444, s["delta"]["km"], ctx["prev_label"], size=22)
    # ore
    x2 = M + col_w + 20
    c.label(x2, 230, "Ore pe traseu")
    v = fmt_int(s["hours"])
    c.text(x2 - 4, 356, v, c.fit(v, display, 140, col_w - 30))
    if s["moving_hours"]:
        c.text(x2, 400, f"{fmt_int(s['moving_hours'])} h în mișcare", sans(30), fill=INK_SOFT)

    c.rect(M, 490, W - M, 492, fill=LINE)
    c.label(M, 556, "Zile pe munte")
    c.text(W - M, 566, fmt_int(s["days"]), display(72), anchor="rs")
    c.rect(M, 600, W - M, 602, fill=LINE)

    if ctx["is_year"]:
        c.label(M, 690, "Urcare, lună cu lună")
        bm = s["best_month"]
        _bars(c, M, 720, W - M, 1170, s["months_ascent"],
              [m[0].upper() for m in LUNI], hi_idx=bm,
              value_fmt=lambda v: f"{fmt_int(v)} m")
        if bm is not None and s["months_ascent"][bm]:
            c.text(M, 1224, f"Cea mai tare lună: {ctx['month_names'][bm]}", sans(30))
    else:
        c.label(M, 690, "Urcare, an cu an")
        years = ctx["by_year"]
        vals = [v for _, v in years]
        hi = vals.index(max(vals)) if vals else None
        _bars(c, M, 720, W - M, 1170, vals, [str(y) for y, _ in years], hi_idx=hi,
              value_fmt=lambda v: f"{fmt_int(v)} m")


def slide_records(c, s, ctx):
    c.text(M, 230, "RECORDURI", display(64), tracking=2)
    rows = []
    if s["highest"] and s["highest"].elev_max_display:
        rows.append(("Cel mai sus", f"{fmt_int(s['highest'].elev_max_display)} m", s["highest"]))
    if s["longest"] and s["longest"].distance_km:
        rows.append(("Cea mai lungă", f"{fmt_dec(s['longest'].distance_km)} km", s["longest"]))
    if s["steepest"] and s["steepest"].ascent_m:
        rows.append(("Cea mai multă urcare", f"↑ {fmt_int(s['steepest'].ascent_m)} m", s["steepest"]))
    if s["longest_time"] and s["longest_time"].duration_min:
        rows.append(("Cea mai lungă zi", fmt_hm(s["longest_time"].duration_min), s["longest_time"]))

    y = 290
    rh = 220
    for label, value, t in rows:
        c.rect(M, y, W - M, y + 2, fill=INK)
        c.label(M, y + 50, label, fill=BLAZE)
        c.text(M - 3, y + 138, value, c.fit(value, display, 88, 520))
        title = c.ellipsize(t.title, sans(28), 520)
        c.text(M, y + 186, title, sans(28))
        meta = _date(t.date) + (f" · {t.massif}" if t.massif else "")
        c.text(M, y + 214, c.ellipsize(meta, mono_reg(20), 520), mono_reg(20), fill=INK_SOFT)
        _spark(c, t, 640, y + 60, W - M, y + 190)
        y += rh + 8


def slide_mountains(c, s, ctx):
    c.text(M, 230, "PE MUNȚI", display(64), tracking=2)

    # masive, cu bare
    c.label(M, 310, f"{len(s['massifs'])} masive" if len(s["massifs"]) != 1 else "1 masiv")
    top = s["massifs"][:6]
    if top:
        mx = top[0][1]
        y = 360
        for name, n in top:
            c.text(M, y + 30, c.ellipsize(name, sans(32), 330), sans(32))
            bx0 = M + 350
            bx1 = bx0 + (W - M - 90 - bx0) * n / mx
            c.rect(bx0, y + 6, bx1, y + 36, fill=INK)
            c.text(W - M, y + 32, f"{n}×", mono(28), anchor="rs")
            y += 56
    else:
        c.text(M, 380, "Completează câmpul „masiv” la ture.", sans(28), fill=INK_SOFT)

    # varfuri peste 2500
    y = 730
    c.rect(M, y - 30, W - M, y - 28, fill=LINE)
    n25 = len(s["over_2500"])
    c.label(M, y + 20, "Peste 2 500 m")
    c.text(W - M, y + 30, str(n25), mono(72), fill=BLAZE if n25 else INK, anchor="rs")
    if n25:
        lines = c.wrap(" · ".join(s["over_2500"]), sans(28), W - 2 * M - 150, max_lines=3)
        for i, ln in enumerate(lines):
            c.text(M, y + 70 + i * 40, ln, sans(28), fill=INK_SOFT)

    # iarna / vara
    y = 1010
    c.rect(M, y - 30, W - M, y - 28, fill=LINE)
    c.label(M, y + 20, "Iarnă / vară")
    tot = (s["winter"] + s["summer"]) or 1
    bx0, bx1 = M, W - M
    split = bx0 + (bx1 - bx0) * s["winter"] / tot
    by0, by1 = y + 50, y + 104
    if s["winter"]:
        c.rect(bx0, by0, split, by1, fill=BLUE)
    if s["summer"]:
        c.rect(split, by0, bx1, by1, fill=AMBER)
    c.rect(bx0, by0, bx1, by1, outline=INK, width=3)
    c.text(M, by1 + 52, f"iarnă: {s['winter']}", mono(28), fill=BLUE)
    c.text(W - M, by1 + 52, f"vară: {s['summer']}", mono(28), fill=AMBER, anchor="rs")


SLIDES = [slide_cover, slide_elevation, slide_distance, slide_records, slide_mountains]


def slide_count():
    return len(SLIDES)


def _story_ridge(story, trail, y_top):
    """In marginea de jos a story-ului: silueta profilului celei mai inalte ture."""
    prof = (trail.profile if trail is not None else None) or {}
    es = prof.get("e") or []
    if len(es) < 2:
        return
    h = STORY_H - y_top
    layer = Image.new("RGB", (W * S, h * S), PAPER)
    d = ImageDraw.Draw(layer)
    lo, hi = min(es), max(es)
    span = (hi - lo) or 1
    n = len(es)
    ridge_top, ridge_bot = h * 0.22, h
    pts = [(i * W * S / (n - 1), (ridge_bot - (e - lo) * (ridge_bot - ridge_top) / span) * S)
           for i, e in enumerate(es)]
    d.polygon([(0, h * S)] + pts + [(W * S, h * S)], fill=(214, 219, 207))
    d.line(pts, fill=INK, width=3 * S, joint="curve")
    story.paste(layer.resize((W, h), Image.LANCZOS), (0, y_top))


def render(idx, s, ctx, fmt="post"):
    """PNG-ul slide-ului idx (de la 1). ctx: period, subtitle, is_year, prev_label..."""
    c = Canvas()
    SLIDES[idx - 1](c, s, ctx)
    _chrome(c, ctx["period_short"], idx, len(SLIDES))
    img = c.final()
    if fmt == "story":
        story = Image.new("RGB", (W, STORY_H), PAPER)
        top = (STORY_H - H) // 2
        story.paste(img, (0, top))
        _story_ridge(story, ctx.get("ridge_trail"), top + H)
        img = story
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()

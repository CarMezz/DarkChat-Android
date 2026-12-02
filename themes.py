"""Темы DarkChat: цвета интерфейса и иконка (плитка + пламя) в одном месте.

Тема = палитра интерфейса + цвета иконки. Иконку можно взять от другой темы
и сменить ей форму (/theme icon, /theme shape).
"""
import colorsys
import re
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except Exception:  # Pillow не установлен: интерфейс работает, иконок нет
    Image = ImageDraw = None

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
MASK_PATH = BASE_DIR / "assets" / "flame_mask.png"
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
SHAPES = {
    "tile": "скруглённый квадрат",
    "circle": "круг",
    "squircle": "мягкий квадрат",
    "flame": "только пламя, без фона",
}


# ---------- цвет ----------
def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def mix(a, b, t):
    """Смешивает цвета: t=0 -> a, t=1 -> b."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex([x + (y - x) * t for x, y in zip(ra, rb)])


def parse_hex(s):
    m = HEX_RE.match(str(s).strip())
    return "#" + m.group(1).lower() if m else None


def _make(name, title, mode, bg, field, fg, accent, code_fg, tile=None, glyph=None, err=None):
    dark = mode == "dark"
    toward = "#ffffff" if dark else "#000000"
    return {
        "name": name, "title": title, "mode": mode,
        "bg": bg, "input": field, "fg": fg,
        "dim": mix(fg, bg, 0.5),
        "accent": accent,
        "user": mix(fg, toward, 0.35),
        "err": err or ("#e06c6c" if dark else "#c0392b"),
        "code_bg": mix(bg, toward, 0.05),
        "code_fg": code_fg,
        "btn": mix(bg, toward, 0.12),
        "scroll": mix(bg, toward, 0.2),
        "tile": tile or mix(bg, accent, 0.28 if dark else 0.16),
        "glyph": glyph or accent,
    }


# ---------- шаблоны ----------
# (имя, описание, режим, фон, поле ввода, текст, акцент, код)
_RAW = [
    ("flame",    "Пламя: бирюза на тёмно-синем (по умолчанию)", "dark",  "#0f1f2e", "#16293c", "#d2dde6", "#35a7a8", "#a8d8c8", "#1a3e60"),
    ("ember",    "Уголёк: оранжевый на графите",                "dark",  "#1a1a1a", "#242424", "#d4d4d4", "#d97757", "#c8d3a8"),
    ("ocean",    "Океан: голубой на глубоком синем",            "dark",  "#0b1622", "#122338", "#cfe0ee", "#4aa8e8", "#9fd8ee"),
    ("forest",   "Лес: зелёный на тёмной хвое",                 "dark",  "#101a14", "#18271e", "#d0ddd3", "#4caf6e", "#b5d9a0"),
    ("violet",   "Фиолет: сиреневый на индиго",                 "dark",  "#17142a", "#201c3a", "#dcd8f0", "#9a7cf0", "#c4b8f5"),
    ("rose",     "Роза: розовый на винном",                     "dark",  "#241218", "#331a23", "#efd9df", "#ec6a95", "#f2b8c8"),
    ("gold",     "Золото: янтарный на коричневом",              "dark",  "#1c1710", "#2a2318", "#e6dcc8", "#e0a526", "#e8d08a"),
    ("crimson",  "Кармин: красный на чёрном",                   "dark",  "#150e0e", "#221515", "#e0d0d0", "#e04848", "#f0a8a0"),
    ("mint",     "Мята: свежий зелёно-голубой",                 "dark",  "#0d1a1a", "#142828", "#d0e6e2", "#3fd0b0", "#a0e8d8"),
    ("mono",     "Графит: серый, без цвета",                    "dark",  "#161616", "#202020", "#d0d0d0", "#bdbdbd", "#cfcfcf"),
    ("cyber",    "Киберпанк: маджента и неон",                  "dark",  "#120a1e", "#1c1030", "#e6dcf5", "#ff3ea5", "#5ef0e8"),
    ("sunset",   "Закат: коралловый на сливовом",               "dark",  "#1e1220", "#2c1a30", "#f0dce0", "#ff7a59", "#ffc08a"),
    ("nord",     "Nord: холодная палитра",                      "dark",  "#2e3440", "#3b4252", "#d8dee9", "#88c0d0", "#a3be8c"),
    ("dracula",  "Dracula: классика редакторов",                "dark",  "#282a36", "#343746", "#f8f8f2", "#bd93f9", "#50fa7b"),
    ("solar",    "Solarized dark",                              "dark",  "#002b36", "#073642", "#93a1a1", "#2aa198", "#b58900"),
    ("terminal", "Терминал: зелёный на чёрном",                 "dark",  "#050805", "#0c120c", "#a8e0a8", "#33ff66", "#7dff9a"),
    ("coffee",   "Кофе: тёплый коричневый",                     "dark",  "#1d1511", "#2a1f19", "#e4d6c8", "#c98a5a", "#e0c090"),
    ("midnight", "Полночь: почти чёрный с синим",               "dark",  "#06080f", "#0d1220", "#c8d0e4", "#5b7cff", "#9fb4ff"),
    ("paper",    "Бумага: светлая, тёплая",                     "light", "#f5f0e6", "#ebe4d4", "#2e2a24", "#c0603a", "#4a6a2a"),
    ("snow",     "Снег: светлая, холодная",                     "light", "#f2f6fa", "#e4ecf4", "#1f2d3a", "#2a7ab8", "#2a6a4a"),
    ("sakura",   "Сакура: светлая, розовая",                    "light", "#faf0f3", "#f2e0e6", "#3a2430", "#d0507a", "#7a3a5a"),
]
THEMES = {r[0]: _make(*r[:8], tile=(r[8] if len(r) > 8 else None)) for r in _RAW}
DEFAULT_THEME = "flame"


def custom_theme(accent, light=False):
    """Строит тему из одного цвета: фон и поля подбираются по оттенку акцента."""
    c = parse_hex(accent)
    if not c:
        return None
    h, s, _v = colorsys.rgb_to_hsv(*[x / 255 for x in _rgb(c)])

    def hsl(hh, ss, ll):
        r, g, b = colorsys.hls_to_rgb(hh, ll, ss)
        return _hex((r * 255, g * 255, b * 255))
    if light:
        t = _make("custom", f"Своя: {c}", "light", hsl(h, 0.35, 0.95), hsl(h, 0.3, 0.90),
                  hsl(h, 0.25, 0.15), c, hsl(h, 0.5, 0.30))
    else:
        t = _make("custom", f"Своя: {c}", "dark", hsl(h, 0.3, 0.09), hsl(h, 0.3, 0.14),
                  hsl(h, 0.15, 0.84), c, hsl((h + 0.08) % 1, 0.5, 0.75))
    return t


def get(name, custom=None):
    """Тема по имени; 'custom' строится из cfg['custom']; неизвестное имя -> тема по умолчанию."""
    if name == "custom" and isinstance(custom, dict):
        t = custom_theme(custom.get("accent", ""), bool(custom.get("light")))
        if t:
            return t
    return THEMES.get(name) or THEMES[DEFAULT_THEME]


# ---------- иконка ----------
def available():
    return Image is not None and MASK_PATH.exists()


def _shape_mask(shape, size):
    """Маска фона иконки (рисуется в 4x и уменьшается: гладкие края)."""
    k = 4
    big = size * k
    m = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(m)
    pad = int(big * 0.06)
    box = (pad, pad, big - pad, big - pad)
    if shape == "circle":
        d.ellipse(box, fill=255)
    elif shape == "squircle":
        d.rounded_rectangle(box, radius=int(big * 0.36), fill=255)
    elif shape == "flame":
        return None
    else:
        d.rounded_rectangle(box, radius=int(big * 0.2), fill=255)
    return m.resize((size, size), Image.LANCZOS)


def render_icon(ui_theme, icon_theme=None, shape="tile", size=256):
    """RGBA-иконка. Цвета берутся из icon_theme (если задана), иначе из ui_theme."""
    if not available():
        return None
    th = icon_theme or ui_theme
    glyph, tile = th["glyph"], th["tile"]
    flame_mask = Image.open(MASK_PATH).convert("L")
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg_mask = _shape_mask(shape, size)
    if bg_mask is not None:
        out.paste(Image.new("RGBA", (size, size), _rgb(tile) + (255,)), mask=bg_mask)
        scale = 0.56
    else:
        scale = 0.86
    fs = int(size * scale)
    fm = flame_mask.resize((fs, fs), Image.LANCZOS)
    off = ((size - fs) // 2, (size - fs) // 2 + (int(size * 0.01) if bg_mask is not None else 0))
    out.paste(Image.new("RGBA", (fs, fs), _rgb(glyph) + (255,)), off, fm)
    return out


def save_ico(img, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


if __name__ == "__main__":
    # python themes.py -> пересоздаёт assets/darkchat.ico (иконка ярлыка по умолчанию)
    t = THEMES[DEFAULT_THEME]
    save_ico(render_icon(t), BASE_DIR / "assets" / "darkchat.ico")
    print("assets/darkchat.ico создан")

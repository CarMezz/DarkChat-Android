"""Мини-разметка ответов: Markdown -> Kivy markup.

Ответ режется на небольшие блоки (абзацы и куски кода): так каждый Label получается
невысоким, и текстура не упирается в лимит GPU на слабых телефонах.
Модуль не зависит от Kivy.
"""
import re

CODE_CHUNK = 25   # строк кода в одном блоке
TEXT_CHUNK = 1500  # символов в одном текстовом блоке (длинные абзацы режем по строкам)

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITAL = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_CODE = re.compile(r"`([^`\n]+)`")
_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")


def escape(s):
    return s.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def split_blocks(text):
    """-> список (kind, text); kind: 'text' или 'code'. Незакрытый ``` считается кодом до конца."""
    out, buf, in_code = [], [], False

    def flush_text():
        para = "\n".join(buf).strip("\n")
        buf.clear()
        if not para.strip():
            return
        for chunk in _cut(para, TEXT_CHUNK):
            out.append(("text", chunk))

    def flush_code():
        lines = list(buf)
        buf.clear()
        if not lines:
            return
        for i in range(0, len(lines), CODE_CHUNK):
            out.append(("code", "\n".join(lines[i:i + CODE_CHUNK])))

    for line in text.split("\n"):
        if line.strip().startswith("```"):
            if in_code:
                flush_code()
            else:
                flush_text()
            in_code = not in_code
            continue
        if in_code:
            buf.append(line)
        elif not line.strip():
            flush_text()
        else:
            buf.append(line)
    flush_code() if in_code else flush_text()
    return out


def _cut(s, limit):
    if len(s) <= limit:
        return [s]
    parts, cur = [], ""
    for line in s.split("\n"):
        while len(line) > limit:  # очень длинная строка без переносов
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit and cur:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


def _inline(s, code_color):
    """Жирный, курсив и `код` внутри одной строки (текст уже должен быть без разметки Kivy)."""
    pieces = _CODE.split(s)  # нечётные элементы - содержимое `...`
    res = []
    for i, p in enumerate(pieces):
        p = escape(p)
        if i % 2:
            res.append(f"[color={code_color}]{p}[/color]")
        else:
            p = _BOLD.sub(r"[b]\1[/b]", p)
            p = _ITAL.sub(r"[i]\1[/i]", p)
            res.append(p)
    return "".join(res)


def text_markup(text, theme):
    lines = []
    for line in text.split("\n"):
        m = _HEAD.match(line)
        if m:
            lines.append(f"[b][color={theme['accent']}]{_inline(m.group(2), theme['code_fg'])}[/color][/b]")
            continue
        m = _BULLET.match(line)
        if m:
            indent = "    " * (len(m.group(1)) // 2)
            lines.append(f"{indent}•  {_inline(m.group(2), theme['code_fg'])}")
            continue
        lines.append(_inline(line, theme["code_fg"]))
    return "\n".join(lines)


def code_markup(code, theme):
    return f"[color={theme['code_fg']}]{escape(code)}[/color]"


def render(text, theme):
    """-> список (kind, markup, raw)."""
    res = []
    for kind, raw in split_blocks(text):
        mk = code_markup(raw, theme) if kind == "code" else text_markup(raw, theme)
        res.append((kind, mk, raw))
    return res

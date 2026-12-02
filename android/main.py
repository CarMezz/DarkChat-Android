"""DarkChat для Android (Kivy). Ядро: core.py, разметка ответов: md.py.

Внешний вид и управление как в ПК-версии: моноширинный шрифт, строка ввода с «>»,
вывод одним потоком, все действия - командами (/help). Единственная кнопка - «Стоп».
"""
import random
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.text import DEFAULT_FONT, LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.resources import resource_find
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import get_color_from_hex as rgba

import core
import md
import themes
import tokens

Window.softinput_mode = "below_target"  # окно поднимается так, чтобы строка ввода была над клавиатурой

# Весь интерфейс - моноширинным шрифтом (как Consolas в ПК-версии).
# Подменяем шрифт по умолчанию, тогда он применяется к кнопкам, полям и всплывающим окнам.
MONO = "data/fonts/RobotoMono-Regular.ttf"
try:
    if resource_find(MONO):
        LabelBase.register(DEFAULT_FONT, fn_regular=MONO, fn_bold=MONO, fn_italic=MONO, fn_bolditalic=MONO)
except Exception:
    pass  # не получилось - останется обычный Roboto, приложение всё равно работает

APP_NAME = "DarkChat"
CLEAR = (0, 0, 0, 0)


# ---------- виджеты ----------
class Panel(BoxLayout):
    """Контейнер со скруглённым фоном."""

    def __init__(self, bg, radius=8, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            Color(*bg)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *_):
        self._rect.pos, self._rect.size = self.pos, self.size


class FlatBtn(ButtonBehavior, Label):
    """Плоская кнопка: скруглённый фон (или без фона), при нажатии подсвечивается."""

    def __init__(self, text, bg=None, down=None, fg=(1, 1, 1, 1), radius=7, left=False, **kw):
        kw.setdefault("font_size", sp(14))
        super().__init__(text=text, color=fg, halign="left" if left else "center", valign="middle", **kw)
        self.bg, self.down = bg, down
        self.padx = dp(10) if left else dp(6)
        with self.canvas.before:
            self._col = Color(*(bg or CLEAR))
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._sync, size=self._sync, state=self._state)
        self._ts()

    def _sync(self, *_):
        self._rect.pos, self._rect.size = self.pos, self.size
        self._ts()

    def _ts(self):
        self.text_size = (max(10, self.width - 2 * self.padx), max(10, self.height))

    def _state(self, *_):
        if self.state == "down":
            self._col.rgba = self.down or self.bg or CLEAR
        else:
            self._col.rgba = self.bg or CLEAR

    def restyle(self, text, bg, down, fg):
        self.text, self.bg, self.down, self.color = text, bg, down, fg
        self._col.rgba = bg or CLEAR


class Block(Label):
    """Текстовый блок с автовысотой и необязательным скруглённым фоном."""

    def __init__(self, bg=None, **kw):
        kw.setdefault("markup", True)
        super().__init__(size_hint_y=None, halign="left", valign="top", **kw)
        self.px, self.py = dp(8), dp(4)
        self._rect = None
        if bg:
            with self.canvas.before:
                Color(*bg)
                self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(6)])
        self.bind(width=self._w, texture_size=self._h, pos=self._sync, size=self._sync)
        self._w()
        self._h()

    def _sync(self, *_):
        if self._rect is not None:
            self._rect.pos, self._rect.size = self.pos, self.size

    def _w(self, *_):
        self.text_size = (max(10, self.width - 2 * self.px), None)

    def _h(self, *_):
        self.height = self.texture_size[1] + 2 * self.py


class MsgView(BoxLayout):
    """Одно сообщение. Пользователь: строка «> текст». Ответ: абзацы и блоки кода."""

    def __init__(self, app, role, **kw):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(2), **kw)
        self.app, self.role = app, role
        self.bind(minimum_height=self.setter("height"))
        self.blocks = []

    def set_text(self, text):
        t = self.app.theme
        fs = sp(self.app.cfg["font_size"])
        if self.role == "user":
            mk = f"[color={t['accent']}][b]>[/b][/color] {md.escape(text or '')}"
            if self.blocks:
                self.blocks[0][1].text = mk
            else:
                b = Block(text=mk, color=rgba(t["user"]), font_size=fs)
                self.add_widget(b)
                self.blocks.append(("user", b))
            return
        data = md.render(text or "…", t)
        for i, (kind, mk, _raw) in enumerate(data):
            if i < len(self.blocks) and self.blocks[i][0] == kind:
                self.blocks[i][1].text = mk
                continue
            while len(self.blocks) > i:
                self.remove_widget(self.blocks.pop()[1])
            bg = rgba(t["code_bg"]) if kind == "code" else None
            b = Block(text=mk, color=rgba(t["fg"]), font_size=fs * (0.9 if kind == "code" else 1), bg=bg)
            self.add_widget(b)
            self.blocks.append((kind, b))
        while len(self.blocks) > len(data):
            self.remove_widget(self.blocks.pop()[1])


def hex_ok(s):
    return themes.parse_hex(s) is not None


# ---------- приложение ----------
HELP = """Команды:
  /new               новый диалог
  /history           список сохранённых диалогов
  /load N            открыть диалог N из списка
  /del N             удалить диалог N
  /models            получить список моделей с сервера
  /model [имя|N]     показать / сменить модель (/model !id - добавить своё id)
  /system [текст]    системный промпт (без текста - сбросить)
  /stream on|off     потоковый вывод
  /ctx N             сколько последних сообщений слать в API
  /think [уровень]   уровень раздумий для текущей модели (без аргумента - варианты)
  /key КЛЮЧ          сохранить API-ключ (для активного провайдера)
  /url АДРЕС         адрес API активного провайдера
  /provider          провайдеры; /provider имя - переключить;
                     /provider add пресет [ключ]; /provider add имя адрес [ключ];
                     /provider del имя
  /usage             расход токенов; /usage limit 200k|off - дневной лимит; /usage reset
  /theme             список тем; /theme имя; /theme random;
                     /theme custom #цвет [light] - своя из одного цвета
  /font N            размер шрифта (12-26)
  /stop              остановить ответ (или кнопка «Стоп»)
  /retry             ответить заново на последнее сообщение
  /edit [текст]      исправить последнее сообщение и отправить заново
  /copy              скопировать последний ответ
  /clear             очистить экран (диалог остаётся)
  /help              эта справка
"""


COMMANDS = [
    ("/new", "", "новый диалог"), ("/history", "", "список диалогов"), ("/load", "N", "открыть диалог"),
    ("/del", "N", "удалить диалог"), ("/models", "", "список моделей с сервера"),
    ("/model", "[имя|N|!id]", "выбрать модель"), ("/system", "[текст]", "системный промпт"),
    ("/stream", "on|off", "потоковый вывод"), ("/ctx", "N", "сообщений в контексте"),
    ("/think", "[уровень]", "уровень раздумий"), ("/key", "КЛЮЧ", "API-ключ"), ("/url", "АДРЕС", "адрес API"),
    ("/provider", "[имя|add|del]", "провайдеры"), ("/usage", "[limit|reset]", "расход токенов"),
    ("/theme", "[имя|random|custom]", "тема"), ("/font", "N", "размер шрифта"), ("/stop", "", "остановить ответ"),
    ("/retry", "", "ответить заново"), ("/edit", "[текст]", "исправить последнее"), ("/copy", "", "копировать ответ"),
    ("/clear", "", "очистить экран"), ("/help", "", "справка"),
]


class DarkChatApp(App):
    title = APP_NAME

    # --- старт ---
    def build(self):
        self.store = core.Store(self.user_data_dir)
        self.cfg = self.store.load_cfg()
        self.tokens = tokens.TokenLog(self.store.usage_path)
        self.api = core.ApiClient()
        self.chat = core.new_chat(self.cfg["model"])
        self.busy = False
        self.gen = 0
        self.reply = ""
        self.shown = None
        self.live = None
        self.list_cache = []
        self.model_names = {}
        self.inp = self.status = self.stop_btn = self.hints = None
        self.wiz = None
        self.kb_open = False
        if core.key_ok(self.cfg):
            self.cfg["onboarded"] = True
        self.status_text, self.status_err = None, False
        self.container = BoxLayout()
        self.apply_theme()
        self.build_ui()
        Clock.schedule_interval(self.tick, 0.12)
        return self.container

    def apply_theme(self):
        self.theme = themes.get(self.cfg["theme"], self.cfg.get("custom"))
        Window.clearcolor = rgba(self.theme["bg"])

    def on_pause(self):
        return True

    # --- интерфейс ---
    def lbl(self, text, dim=False, **kw):
        t = self.theme
        kw.setdefault("font_size", sp(14))
        kw.setdefault("color", rgba(t["dim"] if dim else t["fg"]))
        return Block(text=text, **kw)

    def build_ui(self):
        """Один экран: строка состояния, вывод, строка ввода «> ...» и кнопка «Стоп»."""
        t = self.theme
        draft = self.inp.text if self.inp is not None else ""
        self.container.clear_widgets()
        root = BoxLayout(orientation="vertical", padding=(dp(8), dp(6)), spacing=dp(6))

        self.status = Block(text="", color=rgba(t["dim"]), font_size=sp(11))
        root.add_widget(self.status)

        self.sv = ScrollView(bar_color=rgba(t["scroll"]), bar_inactive_color=rgba(t["scroll"])[:3] + [0.4],
                             bar_width=dp(3), do_scroll_x=False)
        self.msgs = GridLayout(cols=1, size_hint_y=None, spacing=dp(10), padding=(0, dp(4)))
        self.msgs.bind(minimum_height=self.msgs.setter("height"))
        self.sv.add_widget(self.msgs)
        root.add_widget(self.sv)

        self.hints = Panel(rgba(t["btn"]), radius=8, orientation="vertical", size_hint_y=None, height=0)
        root.add_widget(self.hints)
        bar = Panel(rgba(t["input"]), radius=10, size_hint_y=None, height=dp(50),
                    padding=(dp(8), dp(4)), spacing=dp(4))
        bar.add_widget(Label(text=">", bold=True, font_size=sp(18), color=rgba(t["accent"]),
                             size_hint_x=None, width=dp(16)))
        self.inp = TextInput(text=draft, hint_text="сообщение или /help", multiline=False,
                             background_normal="", background_active="", background_color=CLEAR,
                             foreground_color=rgba(t["user"]), hint_text_color=rgba(t["dim"]),
                             cursor_color=rgba(t["accent"]), selection_color=rgba(t["accent"])[:3] + [0.35],
                             font_size=sp(15), padding=(dp(6), dp(12)))
        self.inp.bind(on_text_validate=self.on_enter, text=self.update_hints)
        bar.add_widget(self.inp)
        self.stop_btn = FlatBtn("Стоп", bg=rgba(t["btn"]), down=rgba(themes.mix(t["btn"], t["accent"], 0.35)),
                                fg=rgba(t["dim"]), size_hint_x=None, width=dp(64), font_size=sp(13))
        self.stop_btn.bind(on_release=lambda *_: self.stop())
        bar.add_widget(self.stop_btn)
        root.add_widget(bar)
        self.container.add_widget(root)
        self.set_stop(self.busy)
        self.toast(self.status_text or self.default_status(), self.status_err)
        self.render_chat()
        if not self.cfg.get("onboarded") and self.wiz is None:
            self.start_wizard()

    def set_stop(self, busy):
        b = self.stop_btn
        if b is not None:
            t = self.theme
            b.restyle("Стоп", rgba(t["btn"]), rgba(themes.mix(t["btn"], t["accent"], 0.35)),
                      rgba(t["user"] if busy else t["dim"]))

    def toast(self, text, err=False):
        self.status_text, self.status_err = text, err
        lab = self.status
        if lab is not None:
            lab.text = md.escape(text)
            lab.color = rgba(self.theme["err"] if err else self.theme["dim"])

    def default_status(self):
        c = self.cfg
        used = self.tokens.today_total()
        lim = self.limit()
        tail = f"сегодня: {tokens.short(used)}" + (f"/{tokens.short(lim)}" if lim else "")
        think = c["think"].get(c["model"]) or "default"
        return (f"{APP_NAME}  |  {c['provider']}  |  {c['model'] or 'модель не выбрана'}  |  "
                f"stream: {'on' if c['stream'] else 'off'}  |  think: {think}  |  {tail}")

    def limit(self):
        try:
            return max(0, int(self.cfg.get("daily_limit") or 0))
        except (TypeError, ValueError):
            return 0

    def scroll_end(self):
        Clock.schedule_once(lambda dt: setattr(self.sv, "scroll_y", 0), 0.1)

    def say(self, text, kind="dim"):
        """Строка служебного вывода (ответ на команду) в общем потоке."""
        t = self.theme
        col = {"dim": t["dim"], "err": t["err"], "user": t["user"], "accent": t["accent"], "fg": t["fg"]}[kind]
        self.msgs.add_widget(Block(text=md.escape(text), color=rgba(col), font_size=sp(13)))
        self.scroll_end()

    def render_chat(self):
        t = self.theme
        self.msgs.clear_widgets()
        self.live = None
        ms = self.chat["messages"]
        if not ms and not self.busy:
            self.msgs.add_widget(self.lbl(f"[b]{APP_NAME}[/b]", color=rgba(t["accent"]), font_size=sp(18)))
            self.msgs.add_widget(self.lbl("Введи сообщение или /help для списка команд.", dim=True))
            if not core.key_ok(self.cfg):
                self.msgs.add_widget(self.lbl("API-ключ не задан. Выполни:  /key ТВОЙ_КЛЮЧ",
                                              color=rgba(t["err"])))
        for m in ms:
            v = MsgView(self, m["role"])
            v.set_text(m["content"])
            self.msgs.add_widget(v)
        if self.busy:
            self.live = MsgView(self, "assistant")
            self.live.set_text(self.reply)
            self.msgs.add_widget(self.live)
            self.shown = self.reply
        self.scroll_end()

    # --- ввод ---
    def on_enter(self, *_):
        text = self.inp.text.strip()
        Clock.schedule_once(lambda dt: setattr(self.inp, "focus", True), 0.05)  # клавиатура остаётся
        if not text:
            return
        self.inp.text = ""
        if self.wiz is not None:
            self.wizard(text)
        elif text.startswith("/"):
            self.command(text)
        elif self.busy:
            self.inp.text = text
            self.say("Идёт ответ: подожди или нажми «Стоп».", "err")
        else:
            self.ask(text)

    def refuse(self):
        c = self.cfg
        if not core.key_ok(c):
            return "Сначала введи ключ:  /key ТВОЙ_КЛЮЧ"
        if not c["model"]:
            return "Сначала выбери модель:  /models, затем /model N"
        lim = self.limit()
        if lim and self.tokens.today_total() >= lim:
            return "Дневной лимит токенов исчерпан. Изменить: /usage limit 500k или /usage limit off"
        return ""

    # --- отправка ---
    def ask(self, text):
        why = self.refuse()
        if why:
            self.say(why, "err")
            self.inp.text = text
            return
        self.chat["messages"].append({"role": "user", "content": text})
        if self.chat["title"] == core.NEW_TITLE:
            self.chat["title"] = text[:40]
        self.start_request()

    def start_request(self):
        self.busy = True
        self.reply = ""
        self.gen += 1
        gen = self.gen
        snap = dict(self.cfg)
        snap["think"] = dict(self.cfg["think"])
        msgs = core.api_messages(self.cfg, self.chat)
        self.status_text, self.status_err = None, False
        self.toast(self.default_status())
        self.set_stop(True)
        self.render_chat()
        threading.Thread(target=self.worker, args=(snap, msgs, gen), daemon=True).start()

    def worker(self, cfg, msgs, gen):
        def chunk(p):
            if self.gen == gen:
                self.reply += p

        def note(m):
            Clock.schedule_once(lambda dt: self.toast(m), 0)
        try:
            text, usage = self.api.chat(cfg, msgs, chunk, lambda: self.gen != gen, note)
            Clock.schedule_once(lambda dt: self.finish(gen, text, usage, msgs, cfg), 0)
        except core.Stopped:
            pass
        except Exception as ex:
            Clock.schedule_once(lambda dt, e=str(ex): self.fail(gen, e), 0)

    def tick(self, _dt):
        kh = Window.keyboard_height
        if kh > 0:
            self.kb_open = True
        elif self.kb_open:
            self.kb_open = False
            if self.inp is not None and self.inp.focus:
                self.inp.focus = False  # курсор не остаётся в поле после закрытия клавиатуры
        if self.busy and self.live is not None and self.reply != self.shown:
            self.shown = self.reply
            stick = self.sv.scroll_y <= 0.03
            self.live.set_text(self.reply)
            if stick:
                Clock.schedule_once(lambda dt: setattr(self.sv, "scroll_y", 0), 0)

    def finish(self, gen, text, usage, msgs, cfg):
        if gen != self.gen:
            return
        self.chat["messages"].append({"role": "assistant", "content": text})
        self.store.save_chat(self.chat)
        self.log_usage(usage, msgs, text, cfg)
        self.busy = False
        self.set_stop(False)
        self.toast(self.default_status())
        self.render_chat()

    def fail(self, gen, err):
        if gen != self.gen:
            return
        self.busy = False
        last = self.chat["messages"][-1] if self.chat["messages"] else None
        if last and last["role"] == "user":  # убираем без ответа и возвращаем текст в поле
            self.chat["messages"].pop()
            self.inp.text = last["content"]
        self.status_text, self.status_err = f"Ошибка: {err}", True
        self.set_stop(False)
        self.toast(self.status_text, True)
        self.render_chat()

    def stop(self):
        if not self.busy:
            return
        self.gen += 1
        self.api.abort()
        self.busy = False
        part = self.reply.strip()
        if part:
            self.chat["messages"].append({"role": "assistant", "content": part})
            self.store.save_chat(self.chat)
        else:
            last = self.chat["messages"][-1] if self.chat["messages"] else None
            if last and last["role"] == "user":
                self.chat["messages"].pop()
                self.inp.text = last["content"]
        self.set_stop(False)
        self.toast("Остановлено")
        self.render_chat()

    def log_usage(self, usage, msgs, reply, cfg):
        est, p, c = False, 0, 0
        if isinstance(usage, dict):
            try:
                p = int(usage.get("prompt_tokens") or 0)
                c = int(usage.get("completion_tokens") or 0)
                if not (p or c):
                    p = int(usage.get("total_tokens") or 0)
            except (TypeError, ValueError):
                p = c = 0
        if not (p or c):
            p, c, est = tokens.estimate(msgs), tokens.estimate([{"content": reply}]), True
        self.tokens.add(cfg["provider"], cfg["model"], self.chat["id"], self.chat["title"], p, c, est)

    # --- подсказки к командам ---
    def sub_opts(self, cmd, done):
        c = self.cfg
        n = len(done)
        if cmd == "/stream":
            return [("on", "включить"), ("off", "выключить")] if n == 0 else []
        if cmd == "/think":
            return [("default", "по умолчанию")] + [(x, "") for x in core.think_levels(c["model"] or "")] if n == 0 else []
        if cmd == "/theme":
            if n == 0:
                return [(x, v["title"]) for x, v in themes.THEMES.items()] + [("random", "случайная"), ("custom", "своя из цвета"), ("list", "список")]
            return [("light", "светлая")] if done[0] == "custom" and n == 2 else []
        if cmd == "/usage":
            if n == 0:
                return [("limit", "дневной лимит"), ("reset", "сбросить учёт")]
            return [("off", "без лимита"), ("100k", ""), ("500k", ""), ("1m", "")] if done[0] == "limit" and n == 1 else []
        if cmd == "/provider":
            names = [(p, "переключить") for p in c["providers"]]
            if n == 0:
                return names + [("add", "добавить"), ("del", "удалить")]
            if n == 1 and done[0] == "add":
                return [(p, t_) for p, (_u, t_) in core.PRESETS.items()]
            if n == 1 and done[0] == "del":
                return [(p, "удалить") for p in c["providers"]]
            return []
        if cmd == "/model":
            if n:
                return []
            lst = self.model_list()
            return [(m, f"№{i}") for i, m in enumerate(lst, 1)] or [("!", "своё id: /model !id")]
        if cmd == "/font":
            return [(str(x), "") for x in (14, 16, 18, 20, 24)] if n == 0 else []
        if cmd == "/ctx":
            return [(str(x), "") for x in (6, 10, 20, 40)] if n == 0 else []
        if cmd in ("/load", "/del"):
            return [(str(i), (ch.get("title") or "")[:24]) for i, ch in enumerate(self.list_cache, 1)] if n == 0 else []
        return []

    def hint_items(self, text):
        if self.wiz is not None or not text.startswith("/"):
            return []
        head, sep, rest = text.partition(" ")
        if not sep:
            return [(c, f"{a}  {d}".strip()) for c, a, d in COMMANDS if c.startswith(head.lower())][:6]
        words = rest.split(" ")
        done, last = words[:-1], words[-1]
        return [(o, d) for o, d in self.sub_opts(head.lower(), done)
                if o.lower().startswith(last.lower()) and o != last][:6]

    def update_hints(self, _w, text):
        if self.hints is None:
            return
        t = self.theme
        self.hints.clear_widgets()
        items = self.hint_items(text)
        for ins, desc in items:
            b = FlatBtn(f"{ins}   {desc}".rstrip(), fg=rgba(t["accent"]), down=self.hint_down(), left=True,
                        markup=False, font_size=sp(13), size_hint_y=None, height=dp(32), radius=6)
            b.bind(on_release=lambda *_, i=ins: self.pick_hint(i))
            self.hints.add_widget(b)
        self.hints.height = dp(32) * len(items)

    def hint_down(self):
        t = self.theme
        return rgba(themes.mix(t["btn"], t["accent"], 0.35))

    def pick_hint(self, ins):
        text = self.inp.text
        base = text[:text.rfind(" ") + 1] if " " in text else ""
        self.inp.text = base + ins + " "
        Clock.schedule_once(lambda dt: setattr(self.inp, "focus", True), 0.05)

    # --- первый запуск: выбор провайдера ---
    def start_wizard(self):
        names = list(core.PRESETS)
        lines = [f"  {i}. {core.PRESETS[n][1]}" for i, n in enumerate(names, 1)]
        self.wiz = {"step": "pick", "names": names}
        self.say("Выбери провайдера, введи номер:\n" + "\n".join(lines)
                 + "\n  0. свой (любой OpenAI-совместимый адрес)\n  Чтобы пропустить, напиши: пропустить", "accent")

    def finish_wizard(self, note=""):
        self.wiz = None
        self.cfg["onboarded"] = True
        self.save()
        if note:
            self.say(note, "fg")

    def wizard(self, text):
        w = self.wiz
        step = w["step"]
        self.say("> " + ("***" if step == "key" else text), "user")
        skip = text.lower() in ("пропустить", "skip")
        if skip and step == "key":
            text = ""
        elif skip:
            self.finish_wizard("Хорошо. Провайдера и ключ можно задать позже: /provider и /key. Список команд: /help")
            return
        if step == "pick":
            if text == "0":
                w["step"] = "name"
                self.say("Как назвать провайдера? (одно слово)")
            elif text.isdigit() and 1 <= int(text) <= len(w["names"]):
                n = w["names"][int(text) - 1]
                w.update(step="key", name=n, url=core.PRESETS[n][0])
                self.say(f"{core.PRESETS[n][1]}. Вставь API-ключ (или напиши: пропустить):")
            else:
                self.say("Введи номер из списка.", "err")
        elif step == "name":
            w.update(step="url", name=text.split()[0])
            self.say("Адрес API, например https://api.example.com/v1")
        elif step == "url":
            if not text.startswith(("http://", "https://")):
                self.say("Адрес должен начинаться с http:// или https://", "err")
                return
            w.update(step="key", url=text.rstrip("/"))
            self.say("Вставь API-ключ (или напиши: пропустить):")
        elif step == "key":
            n, err = core.add_provider(self.cfg, w["name"], w["url"], text)
            if not n:
                if w["name"] in self.cfg["providers"]:
                    core.switch_provider(self.cfg, w["name"])
                    self.cfg["api_key"] = text
                else:
                    self.say(err, "err")
                    self.wiz = None
                    self.start_wizard()
                    return
            else:
                core.switch_provider(self.cfg, n)
            self.finish_wizard(f"Провайдер {w['name']} выбран, ключ сохранён.\nДальше: /models, затем /model N")
            self.toast(self.default_status())

    # --- команды ---
    def command(self, line):
        parts = line.split(None, 1)
        name = parts[0][1:].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        shown = f"/{name} ***" if name == "key" and arg else line
        self.say(f"> {shown}", "user")
        fn = getattr(self, "c_" + name, None)
        if fn is None:
            self.say("Неизвестная команда. /help - список.", "err")
            return
        try:
            fn(arg)
        except Exception as ex:
            self.say(f"Ошибка команды: {ex}", "err")

    def save(self):
        self.store.save_cfg(self.cfg)
        self.toast(self.default_status())

    def idle_only(self):
        if self.busy:
            self.say("Сначала дождись ответа или /stop.", "err")
            return False
        return True

    def c_help(self, arg):
        self.say(HELP)

    def c_clear(self, arg):
        self.msgs.clear_widgets()

    def c_stop(self, arg):
        self.stop()

    def c_new(self, arg):
        if not self.idle_only():
            return
        self.chat = core.new_chat(self.cfg["model"])
        self.status_text, self.status_err = None, False
        self.toast(self.default_status())
        self.render_chat()

    def c_history(self, arg):
        self.list_cache = self.store.list_chats()
        if not self.list_cache:
            self.say("Сохранённых диалогов пока нет.")
            return
        lines = []
        for i, c in enumerate(self.list_cache, 1):
            when = time.strftime("%d.%m %H:%M", time.localtime(c.get("created", 0)))
            lines.append(f"{i:>2}. {c.get('title') or core.NEW_TITLE}  ({when}, {len(c.get('messages', []))} сообщ.)")
        self.say("\n".join(lines) + "\n\n/load N - открыть, /del N - удалить")

    def pick_chat(self, arg):
        if not self.list_cache:
            self.list_cache = self.store.list_chats()
        if not arg.isdigit() or not 1 <= int(arg) <= len(self.list_cache):
            self.say("Укажи номер из /history.", "err")
            return None
        return self.list_cache[int(arg) - 1]

    def c_load(self, arg):
        if not self.idle_only():
            return
        c = self.pick_chat(arg)
        if c:
            self.chat = c
            self.status_text, self.status_err = None, False
            self.toast(self.default_status())
            self.render_chat()

    def c_del(self, arg):
        c = self.pick_chat(arg)
        if not c:
            return
        self.store.delete_chat(c["id"])
        if self.chat["id"] == c["id"] and not self.busy:
            self.chat = core.new_chat(self.cfg["model"])
            self.render_chat()
        self.list_cache = self.store.list_chats()
        self.say("Диалог удалён.")

    # модели
    def model_list(self):
        c = self.cfg
        return list(c["models"]) + [m for m in c["extra_models"] if m not in c["models"]]

    def c_models(self, arg):
        if not core.key_ok(self.cfg):
            self.say("Сначала ключ:  /key ТВОЙ_КЛЮЧ", "err")
            return
        self.say("Загружаю список моделей…")
        cfg = dict(self.cfg)

        def work():
            try:
                ids, names = self.api.fetch_models(cfg)
                Clock.schedule_once(lambda dt: self.models_done(ids, names), 0)
            except Exception as ex:
                Clock.schedule_once(lambda dt, e=str(ex): self.say(
                    f"Не удалось получить список: {e}\nПроверь /url и /key либо задай модель: /model !id", "err"), 0)
        threading.Thread(target=work, daemon=True).start()

    def models_done(self, ids, names):
        self.cfg["models"] = ids
        self.model_names.update(names)
        self.store.save_cfg(self.cfg)
        lst = self.model_list()
        lines = []
        for i, m in enumerate(lst, 1):
            nm = names.get(m)
            mark = "*" if m == self.cfg["model"] else " "
            lines.append(f"{mark}{i:>3}. {m}" + (f"  ({nm})" if nm and nm != m else ""))
        self.say(f"Моделей: {len(ids)}\n" + "\n".join(lines) + "\n\n/model N - выбрать")

    def c_model(self, arg):
        c = self.cfg
        if not arg:
            self.say(f"Модель: {c['model'] or 'не выбрана'}\n/models - список, /model N или /model имя - выбрать, "
                     f"/model !id - своё id")
            return
        lst = self.model_list()
        if arg.startswith("!"):
            mid = arg[1:].strip()
            if not mid:
                self.say("Укажи id: /model !id", "err")
                return
            if mid not in c["extra_models"] and mid not in c["models"]:
                c["extra_models"].append(mid)
        elif arg.isdigit():
            if not 1 <= int(arg) <= len(lst):
                self.say("Нет такого номера. Сначала /models.", "err")
                return
            mid = lst[int(arg) - 1]
        else:
            mid = core.resolve_model(arg, lst, self.model_names)
            if not mid:
                self.say("Не нашёл такую модель (или совпадений несколько). /models - список.", "err")
                return
        c["model"] = mid
        self.save()
        self.say(f"Модель: {mid}")

    def c_system(self, arg):
        self.cfg["system"] = arg
        self.save()
        self.say("Системный промпт задан." if arg else "Системный промпт сброшен.")

    def c_stream(self, arg):
        if arg.lower() not in ("on", "off"):
            self.say(f"Потоковый вывод: {'on' if self.cfg['stream'] else 'off'}. Сменить: /stream on|off")
            return
        self.cfg["stream"] = arg.lower() == "on"
        self.save()
        self.say(f"stream: {arg.lower()}")

    def c_ctx(self, arg):
        if not arg.isdigit() or int(arg) < 1:
            self.say(f"Сейчас в API уходит последних сообщений: {self.cfg['max_context']}. Сменить: /ctx N")
            return
        self.cfg["max_context"] = int(arg)
        self.save()
        self.say(f"Последних сообщений в API: {arg}")

    def c_think(self, arg):
        c = self.cfg
        if not c["model"]:
            self.say("Сначала выбери модель: /model", "err")
            return
        lv = core.think_levels(c["model"])
        cur = c["think"].get(c["model"]) or "default"
        if not arg:
            self.say(f"Раздумья для {c['model']}: {cur}\nВарианты: default, " + ", ".join(lv))
            return
        arg = arg.lower()
        if arg == "default":
            c["think"].pop(c["model"], None)
        elif arg in lv:
            c["think"][c["model"]] = arg
        else:
            self.say("Нет такого уровня. Варианты: default, " + ", ".join(lv), "err")
            return
        self.api.no_think.discard(c["model"])
        self.save()
        self.say(f"think: {arg}")

    def c_key(self, arg):
        if not arg:
            self.say("Использование: /key КЛЮЧ", "err")
            return
        self.cfg["api_key"] = arg
        self.save()
        self.say("Ключ сохранён (хранится открытым текстом в приватной папке приложения).")
        if not self.chat["messages"]:
            self.render_chat()

    def c_url(self, arg):
        base = arg.strip().rstrip("/")
        if not base.startswith(("http://", "https://")):
            self.say(f"Адрес: {self.cfg['api_base']}\nСменить: /url https://.../v1", "dim" if not arg else "err")
            return
        self.cfg["api_base"] = base
        self.save()
        self.say(f"Адрес API: {base}")

    def c_provider(self, arg):
        c = self.cfg
        words = arg.split()
        if not words:
            self.say("\n".join(f"{'*' if p == c['provider'] else ' '} {p}  {v.get('api_base', '') if p != c['provider'] else c['api_base']}"
                               for p, v in c["providers"].items())
                     + "\n\n/provider имя - переключить\n/provider add пресет [ключ]  (пресеты: "
                     + ", ".join(sorted(core.PRESETS)) + ")\n/provider add имя адрес [ключ]\n/provider del имя")
            return
        if words[0] == "add":
            if len(words) >= 2 and words[1].lower() in core.PRESETS:
                name, url, key = words[1].lower(), core.PRESETS[words[1].lower()][0], " ".join(words[2:])
            elif len(words) >= 3:
                name, url, key = words[1], words[2], " ".join(words[3:])
            else:
                self.say("Использование: /provider add пресет [ключ]  или  /provider add имя адрес [ключ]", "err")
                return
            n, err = core.add_provider(c, name, url, key)
            if not n:
                self.say(err, "err")
                return
            core.switch_provider(c, n)
            self.save()
            self.say(f"Провайдер {n} добавлен и выбран. Дальше: /key (если не задан), /models")
        elif words[0] == "del" and len(words) == 2:
            if core.delete_provider(c, words[1]):
                self.save()
                self.say(f"Провайдер {words[1]} удалён. Активный: {c['provider']}")
            else:
                self.say("Нельзя: такого нет или он единственный.", "err")
        else:
            if core.switch_provider(c, words[0]):
                self.save()
                self.say(f"Провайдер: {words[0]}, модель: {c['model'] or 'не выбрана'}")
            else:
                self.say("Нет такого провайдера. /provider - список.", "err")

    def c_usage(self, arg):
        w = arg.split()
        if not w:
            self.say(self.tokens.report(self.limit()))
        elif w[0] == "reset":
            self.tokens.reset()
            self.say("Учёт токенов сброшен.")
            self.toast(self.default_status())
        elif w[0] == "limit" and len(w) == 2:
            if w[1].lower() in ("off", "0"):
                self.cfg["daily_limit"] = 0
            else:
                n = tokens.parse_amount(w[1])
                if n is None:
                    self.say("Укажи число вроде 200k или 150000, либо off.", "err")
                    return
                self.cfg["daily_limit"] = n
            self.save()
            self.say("Дневной лимит: " + (tokens.short(self.limit()) if self.limit() else "нет"))
        else:
            self.say("Использование: /usage, /usage limit 200k|off, /usage reset", "err")

    def c_theme(self, arg):
        c = self.cfg
        w = arg.split()
        if not w or w[0] == "list":
            self.say("\n".join(f"{'*' if n == c['theme'] else ' '} {n:<9} {v['title']}" for n, v in themes.THEMES.items())
                     + "\n\n/theme имя, /theme random, /theme custom #цвет [light]")
            return
        if w[0] == "random":
            c["theme"] = random.choice(list(themes.THEMES))
        elif w[0] == "custom":
            col = themes.parse_hex(w[1]) if len(w) > 1 else None
            if not col:
                self.say("Использование: /theme custom #rrggbb [light]", "err")
                return
            c["custom"] = {"accent": col, "light": "light" in [x.lower() for x in w[2:]]}
            c["theme"] = "custom"
        elif w[0] in themes.THEMES:
            c["theme"] = w[0]
        else:
            self.say("Нет такой темы. /theme - список.", "err")
            return
        self.store.save_cfg(c)
        self.apply_theme()
        self.build_ui()
        self.say(f"Тема: {c['theme']}")

    def c_font(self, arg):
        if not arg.isdigit():
            self.say(f"Размер шрифта: {self.cfg['font_size']}. Сменить: /font 12..26")
            return
        self.cfg["font_size"] = min(26, max(12, int(arg)))
        self.store.save_cfg(self.cfg)
        self.render_chat()
        self.say(f"Размер шрифта: {self.cfg['font_size']}")

    # повтор, правка, копирование
    def c_retry(self, arg):
        ms = self.chat["messages"]
        if not self.idle_only() or not ms:
            return
        if ms[-1]["role"] == "assistant":
            ms.pop()
        if not ms or ms[-1]["role"] != "user":
            return
        why = self.refuse()
        if why:
            self.say(why, "err")
            return
        self.start_request()

    def c_edit(self, arg):
        ms = self.chat["messages"]
        if not self.idle_only():
            return
        idx = next((i for i in range(len(ms) - 1, -1, -1) if ms[i]["role"] == "user"), None)
        if idx is None:
            self.say("Нечего править.", "err")
            return
        old = ms[idx]["content"]
        del ms[idx:]
        if ms:
            self.store.save_chat(self.chat)
        else:
            self.store.delete_chat(self.chat["id"])
        if arg:
            self.ask(arg)
        else:
            self.inp.text = old
            self.render_chat()
            self.say("Правь сообщение в строке ввода и отправляй.")

    def c_copy(self, arg):
        last = next((m for m in reversed(self.chat["messages"]) if m["role"] == "assistant"), None)
        if not last:
            self.say("Ответов пока нет.", "err")
            return
        Clipboard.copy(last["content"])
        self.say("Скопировано.")


if __name__ == "__main__":
    DarkChatApp().run()

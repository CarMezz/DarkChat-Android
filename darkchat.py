"""
DarkChat - десктопный чат для OpenAI-совместимого API (darkapi.shop)
Установка:  pip install customtkinter requests
Запуск:     python darkchat.py
Сборка:     pip install pyinstaller
            pyinstaller --onefile --noconsole darkchat.py
"""
import base64
import copy
import json
import os
import queue
import sys
import threading
import time
import uuid
from pathlib import Path

from tkinter import messagebox

import customtkinter as ctk
import requests

import mcp_client
import stt
import tg_bot
import themes
import tokens
import tray
import vault

APP_NAME = "DarkChat"
DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
CHATS_DIR = DATA_DIR / "chats"
CFG_PATH = DATA_DIR / "config.json"
IMAGES_DIR = DATA_DIR / "images"   # картинки из Telegram
USAGE_PATH = DATA_DIR / "usage.json"
LOAD_WARN = []                    # предупреждения при чтении config.json
MAX_IMAGE_MSGS = 3                # картинки каких последних сообщений уходят в API
SECRET_KEYS = ("api_key", "tg_token")

# Названия из каталога сайта. Это НЕ id для API, поэтому в выбор они не попадают:
# используются только для очистки старого config.json. Настоящие id берутся с сервера.
BUILTIN_MODELS = [
    "Claude Fable 5.2",
    "Claude Haiku 5.5",
    "Claude Opus 5.5",
    "Claude Sonnet 5.5",
    "DeepSeek V4.1 Flash 1017",
    "DeepSeek V4.1 Flash 1017 Uncensored",
    "DeepSeek V4 Pro",
    "Gemini 4 Hydrogen",
    "GLM 5.3",
    "GLM 5.3 Flash",
    "GLM 5.3 Flash Uncensored",
    "GPT-6.1 Terra",
    "GPT-6.2 Astra",
    "GPT-6.2 Sol",
    "GPT-6 Luna",
    "GPT Image 2.5 Sunburst",
    "Kimi K3.1 Pro",
    "MiniMax M3.1 Flash Preview",
    "Qwen 3.8 Flash",
]

DEFAULT_CFG = {
    "api_base": "https://darkapi.shop/v1",
    "api_key": "",
    "model": "gpt-5.5",
    "models": ["gpt-5.5", "claude-opus-5", "gemini-4"],
    "think": {},           # уровень раздумий по моделям: {id модели: уровень}
    "extra_models": [],    # свои id, добавленные вручную (/model !id)
    "provider": "darkapi", # активный провайдер (профили лежат в providers)
    "providers": {},
    "tg_enabled": False,   # Telegram-пульт (управление с телефона)
    "tg_token": "",
    "tg_user_id": 0,       # бот слушается только этого Telegram ID
    "tg_proxy": "",        # например http://127.0.0.1:10809, если Telegram на ПК заблокирован
    "stt_model": "small",   # модель Whisper для голосовых: tiny, base, small, medium
    "stt_lang": "ru",       # язык речи или auto
    "stream": False,       # как в твоём aichat; можно включить командой /stream on
    "max_context": 20,     # сколько последних сообщений уходит в API (экономит лимит)
    "system": "",
    "tools": False,        # включается командой /tools on
    "approve": "smart",    # ask - спрашивать всегда, smart - только про изменяющие, auto - не спрашивать
    "theme": themes.DEFAULT_THEME,  # тема интерфейса (/theme)
    "icon_theme": "",      # иконка от другой темы; пусто = как у интерфейса
    "icon_shape": "tile",  # форма иконки: tile, circle, squircle, flame
    "custom": {},          # своя тема из одного цвета: {"accent": "#rrggbb", "light": false}
    "tray": False,         # крестик сворачивает в трей (/tray on)
    "daily_limit": 0,      # лимит токенов в сутки, 0 = без лимита (/usage limit)
    "max_steps": 8,        # максимум раундов вызова инструментов за один вопрос
    "mcp_servers": {
        "files": {
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-filesystem",
                     str(Path.home() / "DarkChat-workspace")],
            "mkdir": [str(Path.home() / "DarkChat-workspace")],
        },
        "browser": {
            "command": "npx",
            "args": ["-y", "@playwright/mcp@latest"],
        },
    },
}

FONT = ("Consolas", 14)
APP_ID = "DarkChat.App"           # чтобы значок на панели задач был свой, а не питоновский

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
  /steps N           максимум раундов MCP-инструментов за запрос (0 = без лимита)
  /think [уровень]   уровень раздумий для текущей модели (без аргумента - варианты)
  /key КЛЮЧ          сохранить API-ключ (для активного провайдера)
  /provider          провайдеры; /provider имя - переключить;
                     /provider add - мастер: пресеты или свой адрес;
                     /provider add пресет [ключ]; /provider add имя адрес [ключ];
                     /provider del имя
  /tg                статус Telegram-бота; /tg token ТОКЕН; /tg bind (привязка по коду);
                     /tg unbind; /tg user ID (вручную);
                     /tg on|off; /tg proxy адрес|off
  /stt model tiny|base|small|medium; /stt lang ru|en|auto   (голосовые из Telegram)
  /tools on|off      MCP-инструменты (файлы, браузер)
  /mcp               подключённые серверы и инструменты
  /approve ask|smart|auto   когда спрашивать разрешение на вызов
  /stop              остановить ответ (также кнопка «Стоп» и Esc)
  /retry             ответить заново на последнее сообщение
  /edit [текст]      исправить последнее сообщение и отправить заново
  /usage             расход токенов; /usage limit 200k|off - дневной лимит; /usage reset
  /theme             цвет и иконка: /theme список; /theme имя - применить;
                     /theme random; /theme custom #цвет [light] - своя из одного цвета;
                     /theme icon имя|off - иконка от другой темы; /theme shape форма
  /tray on|off       крестик сворачивает в трей (иконка в трее есть всегда)
  /vault             как хранятся ключи
  /clear             очистить экран (диалог остаётся)
  /help              эта справка
  /exit              выход

Картинки: фото, присланное боту в Telegram, уходит модели как изображение (нужна модель
со зрением). На ПК картинку клади в папку DarkChat-workspace и проси модель прочитать
файл (нужно /tools on).
"""


def load_cfg():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CHATS_DIR.mkdir(parents=True, exist_ok=True)
    cfg = dict(DEFAULT_CFG)
    if CFG_PATH.exists():
        try:
            saved = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    plain_secrets = reveal_secrets(cfg)

    # Старые версии записывали в список названия из каталога (не id) - убираем их.
    saved_models = cfg.get("models", [])
    if not isinstance(saved_models, list):
        saved_models = []
    cfg["models"] = list(dict.fromkeys(
        m for m in saved_models if isinstance(m, str) and m not in BUILTIN_MODELS
    )) or list(DEFAULT_CFG["models"])
    if not isinstance(cfg.get("think"), dict):
        cfg["think"] = {}
    provs = cfg.get("providers")
    if not isinstance(provs, dict) or not provs:
        provs = {"darkapi": {k: cfg.get(k) for k in PROV_KEYS}}
    jaxis_models = ["deepseek-v4.1-flash", "GLM-5.3-flash"]
    provs.setdefault("jaxis", {"api_base": "https://31.77.197.234.sslip.io/v1",
                               "api_key": "", "model": jaxis_models[0],
                               "models": list(jaxis_models), "extra_models": list(jaxis_models)})
    cfg["providers"] = provs
    if cfg.get("provider") not in provs:
        cfg["provider"] = next(iter(provs))
    ms = cfg.get("mcp_servers")
    if isinstance(ms, dict):
        ms.setdefault("apps", {"builtin": "apps"})
    if plain_secrets and vault.available():
        try:
            save_cfg(cfg)  # старый config.json с открытыми ключами -> перезаписываем зашифрованным
        except Exception:
            pass
    return cfg


# Базовые провайдеры (OpenAI-совместимые адреса). Адреса могут меняться - проверяй в документации.
PRESETS = {
    "openai": ("https://api.openai.com/v1", "OpenAI"),
    "openrouter": ("https://openrouter.ai/api/v1", "OpenRouter - модели разных компаний"),
    "deepseek": ("https://api.deepseek.com/v1", "DeepSeek"),
    "anthropic": ("https://api.anthropic.com/v1", "Claude, OpenAI-совместимый режим"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "Google Gemini"),
    "groq": ("https://api.groq.com/openai/v1", "Groq"),
    "mistral": ("https://api.mistral.ai/v1", "Mistral"),
    "xai": ("https://api.x.ai/v1", "xAI Grok"),
    "ollama": ("http://localhost:11434/v1", "Ollama на этом ПК, ключ не нужен"),
    "lmstudio": ("http://localhost:1234/v1", "LM Studio на этом ПК, ключ не нужен"),
}


def is_local(base):
    b = str(base).lower()
    return "://localhost" in b or "://127.0.0.1" in b or "://[::1]" in b


def key_ok(cfg):
    # ключ нужен всем, кроме локальных серверов (Ollama, LM Studio)
    return bool(cfg.get("api_key")) or is_local(cfg.get("api_base", ""))


PROV_KEYS = ("api_base", "api_key", "model", "models", "extra_models")


def secret_slots(cfg):
    # (словарь, ключ) для каждого непустого секрета: ключи API и токен Telegram-бота
    slots = [(cfg, k) for k in SECRET_KEYS]
    for pr in (cfg.get("providers") or {}).values():
        if isinstance(pr, dict):
            slots.append((pr, "api_key"))
    return [(d, k) for d, k in slots if isinstance(d.get(k), str) and d[k]]


def reveal_secrets(cfg):
    # Расшифровывает секреты после чтения config.json. True - если нашлись открытые (старый формат)
    plain, failed = False, False
    for d, k in secret_slots(cfg):
        if vault.is_protected(d[k]):
            val = vault.unprotect(d[k])
            if val is None:
                d[k], failed = "", True
            else:
                d[k] = val
        else:
            plain = True
    if failed:
        LOAD_WARN.append("Не удалось расшифровать ключи в config.json: файл создан на другом ПК "
                         "или в другой учётной записи Windows. Введи их заново: /key, /tg token.")
    return plain


def save_cfg(cfg):
    prov, name = cfg.get("providers"), cfg.get("provider")
    if isinstance(prov, dict) and name in prov:
        prov[name] = {k: cfg.get(k) for k in PROV_KEYS}
    out = copy.deepcopy(cfg)
    for d, k in secret_slots(out):
        d[k] = vault.protect(d[k])
    tmp = CFG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CFG_PATH)


def new_chat(model):
    return {"id": uuid.uuid4().hex[:8], "title": "Новый диалог",
            "model": model, "created": time.time(), "messages": []}


def save_chat(chat):
    if not chat["messages"]:
        return
    (CHATS_DIR / f"{chat['id']}.json").write_text(
        json.dumps(chat, ensure_ascii=False, indent=2), encoding="utf-8")


def list_chats():
    out = []
    for p in CHATS_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    out.sort(key=lambda c: c.get("created", 0), reverse=True)
    return out


def norm(x):
    return "".join(ch for ch in str(x).lower() if ch.isalnum())


def resolve_model(name, ids, names=None):
    # Подбирает настоящий id по id или по названию («Claude Opus 5.5» -> claude-opus-5.5)
    names = names or {}
    if name in ids:
        return name
    n = norm(name)
    if not n:
        return None
    for i in ids:
        if norm(i) == n or norm(names.get(i, "")) == n:
            return i
    part = [i for i in ids if n in norm(i) or n in norm(names.get(i, ""))]
    if not part:
        return None
    part.sort(key=lambda i: len(norm(i)))
    if len(part) > 1 and len(norm(part[0])) == len(norm(part[1])):
        return None
    return part[0]


THINK_FAMILIES = (
    ("claude", ("claude",)), ("gpt", ("gpt",)), ("gemini", ("gemini",)),
    ("deepseek", ("deepseek",)), ("glm", ("glm",)), ("qwen", ("qwen",)),
    ("kimi", ("kimi",)), ("minimax", ("minimax",)),
)
EFFORT_LEVELS = ["off", "low", "medium", "high"]
THINK_LEVELS = {
    "claude": ["off", "low", "medium", "high", "max"],
    "deepseek": ["off", "on"],
    "glm": ["off", "on"],
    "qwen": ["off", "on"],
}
CLAUDE_BUDGET = {"low": 2048, "medium": 8192, "high": 24000, "max": 48000}


def model_family(mid):
    m = str(mid).lower()
    for fam, keys in THINK_FAMILIES:
        if any(k in m for k in keys):
            return fam
    return "other"


def think_levels(mid):
    return THINK_LEVELS.get(model_family(mid), EFFORT_LEVELS)


def think_params(mid, level):
    # Доп. поля запроса для выбранного уровня раздумий (зависят от семейства модели)
    if not level:
        return {}
    fam = model_family(mid)
    if fam == "claude":
        b = CLAUDE_BUDGET.get(level)
        if not b:
            return {}
        return {"thinking": {"type": "enabled", "budget_tokens": b},
                "max_tokens": b + 4096}
    if fam in ("deepseek", "glm"):
        return {"thinking": {"type": "enabled" if level == "on" else "disabled"}}
    if fam == "qwen":
        return {"enable_thinking": level == "on"}
    if level in ("low", "medium", "high"):
        return {"reasoning_effort": level}
    return {}


IMG_MIME_BY_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                   ".webp": "image/webp", ".gif": "image/gif"}


def image_data_url(name):
    p = IMAGES_DIR / Path(name).name
    mime = IMG_MIME_BY_EXT.get(p.suffix.lower())
    try:
        raw = p.read_bytes()
    except OSError:
        return None
    if not mime:
        return None
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def msg_to_api(m, with_images=True):
    # Сообщение диалога -> формат API (без служебных полей; картинки как image_url)
    imgs = m.get("images") or []
    if not imgs:
        return {"role": m["role"], "content": m["content"]}
    parts = [{"type": "text", "text": m["content"]}]
    for name in imgs:
        url = image_data_url(name) if with_images else None
        if url:
            parts.append({"type": "image_url", "image_url": {"url": url}})
        else:
            parts.append({"type": "text", "text": "[изображение не отправлено]"})
    return {"role": m["role"], "content": parts}


class Renderer:
    """Построчно выводит текст, подсвечивая блоки кода ```...```"""

    def __init__(self, write):
        self.write = write
        self.buf = ""
        self.in_code = False

    def feed(self, text):
        self.buf += text
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self._line(line + "\n")

    def finish(self):
        if self.buf:
            self._line(self.buf)
            self.buf = ""
        self.in_code = False

    def _line(self, line):
        if line.strip().startswith("```"):
            self.in_code = not self.in_code
            self.write(line, "fence")
        else:
            self.write(line, "code" if self.in_code else "ai")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = load_cfg()
        self.chat = new_chat(self.cfg["model"])
        self.q = queue.Queue()
        self.busy = False
        self.reply = ""
        self.renderer = None
        self.known_models = list(self.cfg["models"])
        self.cmd_history, self.cmd_idx = [], 0
        self.list_cache = []
        self.mcp = mcp_client.McpManager()
        self.model_names = {}
        self.models_loaded = False
        self.no_think = set()
        self.wiz = None
        self.tg = None
        self.tg_origin = False
        self.tg_capture = None
        self.tg_cap_t = 0.0
        self.tg_cap_deadline = 0.0
        self.gen = 0               # номер текущего запроса; /stop увеличивает его
        self.cur_resp = None       # ответ, который можно оборвать (потоковый режим)
        self.refusal = ""
        self.no_stream_opts = set()
        self.tokens = tokens.TokenLog(USAGE_PATH)

        self.t = self.current_theme()
        ctk.set_appearance_mode(self.t["mode"])
        self.title(APP_NAME)
        self.geometry("980x680")
        self.minsize(600, 400)
        self.configure(fg_color=self.t["bg"])

        self.header = ctk.CTkLabel(self, text="", anchor="w", font=FONT,
                                   text_color=self.t["dim"], fg_color=self.t["bg"])
        self.header.pack(fill="x", padx=16, pady=(10, 0))

        self.out = ctk.CTkTextbox(self, font=FONT, fg_color=self.t["bg"], text_color=self.t["fg"],
                                  wrap="word", border_width=0, state="disabled")
        self.out.pack(fill="both", expand=True, padx=10, pady=6)

        self.bar = ctk.CTkFrame(self, fg_color=self.t["input"], corner_radius=6)
        bar = self.bar
        bar.pack(fill="x", padx=12, pady=(0, 12))
        self.prompt = ctk.CTkLabel(bar, text=">", font=("Consolas", 16, "bold"),
                                   text_color=self.t["accent"], width=24)
        self.prompt.pack(side="left", padx=(10, 0))
        self.stop_btn = ctk.CTkButton(bar, text="Стоп", width=64, height=28, font=("Consolas", 13),
                                      fg_color=self.t["btn"], hover_color=self.t["accent"],
                                      text_color=self.t["user"], text_color_disabled=self.t["dim"],
                                      state="disabled", command=self.stop)
        self.stop_btn.pack(side="right", padx=(0, 8))
        self.entry = ctk.CTkEntry(bar, font=FONT, fg_color=self.t["input"], border_width=0,
                                  text_color=self.t["user"], placeholder_text="сообщение или /help")
        self.entry.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        self.entry.bind("<Return>", self.on_enter)
        self.entry.bind("<Up>", self.hist_up)
        self.entry.bind("<Down>", self.hist_down)
        self.bind("<Escape>", lambda _e: self.stop() if self.busy else None)
        self.entry.focus()

        self.tray = None
        self.apply_theme(save=False)
        self.welcome()
        self.update_header()
        self.after(50, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.on_close_request)
        self.tray_start()
        self.after(3000, self.tray_tick)
        if self.cfg["tg_enabled"] and self.cfg["tg_token"]:
            self.tg_start()
        if key_ok(self.cfg):
            threading.Thread(target=self.fetch_models, args=(True,), daemon=True).start()

    # ---------- темы, иконка, трей ----------
    def current_theme(self):
        return themes.get(self.cfg.get("theme"), self.cfg.get("custom"))

    def icon_image(self, size=256):
        it = self.cfg.get("icon_theme")
        icon_t = themes.get(it, self.cfg.get("custom")) if it else None
        return themes.render_icon(self.t, icon_t, self.cfg.get("icon_shape", "tile"), size)

    def apply_theme(self, save=True):
        t = self.t = self.current_theme()
        ctk.set_appearance_mode(t["mode"])
        self.configure(fg_color=t["bg"])
        self.header.configure(text_color=t["dim"], fg_color=t["bg"])
        self.out.configure(fg_color=t["bg"], text_color=t["fg"],
                           scrollbar_button_color=t["scroll"],
                           scrollbar_button_hover_color=t["accent"])
        for tag, fg, bg in (("ai", t["fg"], None), ("user", t["user"], None),
                            ("accent", t["accent"], None), ("dim", t["dim"], None),
                            ("err", t["err"], None), ("fence", t["dim"], t["code_bg"]),
                            ("code", t["code_fg"], t["code_bg"])):
            self.out.tag_config(tag, foreground=fg, background=bg or t["bg"])
        self.bar.configure(fg_color=t["input"])
        self.prompt.configure(text_color=t["accent"])
        self.stop_btn.configure(fg_color=t["btn"], hover_color=t["accent"],
                                text_color=t["user"], text_color_disabled=t["dim"])
        self.entry.configure(fg_color=t["input"], text_color=t["user"])
        self.apply_icon()
        if save:
            save_cfg(self.cfg)

    def apply_icon(self):
        # значок окна и панели задач (.ico во временной папке данных) и значок в трее
        img = self.icon_image()
        if img is None:
            return
        try:
            ico = themes.save_ico(img, DATA_DIR / "icon.ico")
            self.iconbitmap(str(ico))
            # customtkinter ставит свою иконку с задержкой и затирает нашу - повторяем
            self.after(300, lambda: self._set_ico(str(ico)))
        except Exception:
            pass
        if self.tray:
            self.tray.refresh(img.resize((64, 64)))

    def _set_ico(self, path):
        try:
            self.iconbitmap(path)
        except Exception:
            pass

    def tg_status(self):
        if not self.cfg.get("tg_enabled") or not self.cfg.get("tg_token"):
            return "Telegram: выключен"
        if not self.tg:
            return "Telegram: не запущен"
        if self.tg.error:
            return "Telegram: ошибка"
        if not self.cfg.get("tg_user_id"):
            return "Telegram: ждёт привязки"
        name = getattr(self.tg, "username", "")
        return "Telegram: подключён" + (f" (@{name})" if name else "")

    def tray_state(self):
        return {"themes": [(n, t["title"].split(":")[0]) for n, t in themes.THEMES.items()],
                "theme": self.cfg.get("theme"),
                "close_to_tray": bool(self.cfg.get("tray"))}

    def tray_start(self):
        if not tray.available() or not themes.available():
            return
        img = self.icon_image()
        if img is None:
            return
        # действия из потока трея передаются в основной поток через очередь
        put = lambda *a: self.q.put(("tray", a[0], a[1] if len(a) > 1 else None))
        self.tray = tray.Tray(img.resize((64, 64)), self.tg_status, self.tray_state,
                              lambda: put("open"), lambda: put("toggle"),
                              lambda n: put("theme", n), lambda: put("exit"))
        if not self.tray.start():
            self.tray = None

    def tray_tick(self):
        if self.tray:
            self.tray.refresh()
        self.after(3000, self.tray_tick)

    def show_window(self):
        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))
        self.focus_force()
        self.entry.focus()

    def set_theme(self, name):
        self.cfg["theme"] = name
        self.apply_theme()

    def theme_cmd(self, arg):
        parts = arg.split()
        sub = parts[0].lower() if parts else ""
        names = list(themes.THEMES)
        if not themes.available():
            self.write("Для иконок нужен Pillow (pip install pillow). Цвета интерфейса работают и без него.\n", "dim")
        if sub in ("", "list"):
            cur = self.cfg.get("theme")
            for i, (n, t) in enumerate(themes.THEMES.items(), 1):
                tag = f"th_{n}"
                self.out.tag_config(tag, foreground=t["accent"])
                self.write(f" {'*' if n == cur else ' '}{i:>2}. ", "dim")
                self.write(f"{n:<9}", tag)
                self.write(f" {t['title']}\n", "dim")
            if cur == "custom":
                self.write(f" *    custom    {self.t['title']}\n", "dim")
            self.write(f"Иконка: форма {self.cfg.get('icon_shape')}, "
                       f"цвета {self.cfg.get('icon_theme') or 'как у темы'}.\n"
                       "Применить: /theme имя или номер. Ещё: random, custom #цвет, icon имя|off, shape форма.\n"
                       "Формы: " + ", ".join(f"{k} ({v})" for k, v in themes.SHAPES.items()) + "\n\n", "dim")
            return
        if sub == "random":
            import random
            pool = [n for n in names if n != self.cfg.get("theme")]
            sub = random.choice(pool)
            parts = [sub]
        if sub == "custom":
            hexv = themes.parse_hex(parts[1]) if len(parts) > 1 else None
            if not hexv:
                self.write("Пример: /theme custom #ff8800   или   /theme custom #2a7ab8 light\n\n", "err")
                return
            self.cfg["custom"] = {"accent": hexv, "light": "light" in [p.lower() for p in parts[2:]]}
            self.set_theme("custom")
            self.write(f"Своя тема из цвета {hexv}.\n\n", "accent")
            return
        if sub == "icon":
            v = parts[1].lower() if len(parts) > 1 else ""
            if v in ("off", "auto", "-"):
                self.cfg["icon_theme"] = ""
            elif v.isdigit() and 1 <= int(v) <= len(names):
                self.cfg["icon_theme"] = names[int(v) - 1]
            elif v in themes.THEMES:
                self.cfg["icon_theme"] = v
            else:
                self.write("Пример: /theme icon ember  (иконка в цветах ember), /theme icon off - как у темы\n\n", "err")
                return
            self.apply_icon()
            save_cfg(self.cfg)
            self.write(f"Иконка: {self.cfg['icon_theme'] or 'как у темы'}\n\n", "dim")
            return
        if sub == "shape":
            v = parts[1].lower() if len(parts) > 1 else ""
            if v not in themes.SHAPES:
                self.write("Формы: " + ", ".join(themes.SHAPES) + "\n\n", "err")
                return
            self.cfg["icon_shape"] = v
            self.apply_icon()
            save_cfg(self.cfg)
            self.write(f"Форма иконки: {v}\n\n", "dim")
            return
        if sub.isdigit() and 1 <= int(sub) <= len(names):
            sub = names[int(sub) - 1]
        if sub not in themes.THEMES:
            self.write("Нет такой темы. Список: /theme\n\n", "err")
            return
        self.set_theme(sub)
        self.write(f"Тема: {sub}. {themes.THEMES[sub]['title']}\n\n", "accent")

    def tray_cmd(self, arg):
        v = arg.lower()
        if v in ("on", "1", "да"):
            if not self.tray:
                self.write("Трей недоступен: нужны pystray и Pillow (pip install pystray pillow). "
                           "Без него крестик закрывает программу.\n\n", "err")
                return
            self.cfg["tray"] = True
        elif v in ("off", "0", "нет"):
            self.cfg["tray"] = False
        else:
            self.write(f"Трей: {'есть' if self.tray else 'недоступен'}, сворачивание по крестику: "
                       f"{'on' if self.cfg.get('tray') else 'off'}  (/tray on|off)\n\n", "dim")
            return
        save_cfg(self.cfg)
        if self.tray:
            self.tray.refresh()
        self.write(f"Сворачивание в трей по крестику: {'on' if self.cfg['tray'] else 'off'}\n\n", "dim")

    # ---------- вывод ----------
    def write(self, text, tag="ai"):
        if self.tg_capture is not None:
            self.tg_capture.append(text)
            self.tg_cap_t = time.time()
        self.out.configure(state="normal")
        self.out.insert("end", text, tag)
        self.out.configure(state="disabled")
        self.out.see("end")

    def clear_screen(self):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.configure(state="disabled")

    def welcome(self):
        self.write(f"{APP_NAME}\n", "accent")
        self.write("Введи сообщение или /help для списка команд.\n", "dim")
        for w in LOAD_WARN:
            self.write("\n" + w + "\n", "err")
        if not key_ok(self.cfg):
            self.write("\nAPI-ключ не задан. Выполни:  /key tc_live_...\n", "err")
        self.write("\n")

    def update_header(self):
        c = self.chat
        self.header.configure(
            text=f"{APP_NAME}  |  {self.cfg['provider']}  |  {self.cfg['model']}  |  {c['title']}  |  "
                 f"stream: {'on' if self.cfg['stream'] else 'off'}  |  "
                 f"tools: {'on' if self.cfg['tools'] else 'off'}  |  "
                 f"think: {self.cfg['think'].get(self.cfg['model'], 'default')}  |  "
                 f"сегодня: {tokens.short(self.tokens.today_total())}")
        self.stop_btn.configure(state="normal" if self.busy else "disabled")

    def replay_chat(self):
        self.clear_screen()
        for m in self.chat["messages"]:
            if m["role"] == "user":
                self.write(f"> {m['content']}\n", "user")
                if m.get("images"):
                    self.write(f"  [изображений: {len(m['images'])}]\n", "dim")
                self.write("\n")
            else:
                r = Renderer(self.write)
                r.feed(m["content"])
                r.finish()
                self.write("\n")

    # ---------- ввод ----------
    def hist_up(self, _):
        if self.cmd_history and self.cmd_idx > 0:
            self.cmd_idx -= 1
            self.entry.delete(0, "end")
            self.entry.insert(0, self.cmd_history[self.cmd_idx])

    def hist_down(self, _):
        self.entry.delete(0, "end")
        if self.cmd_idx < len(self.cmd_history) - 1:
            self.cmd_idx += 1
            self.entry.insert(0, self.cmd_history[self.cmd_idx])
        else:
            self.cmd_idx = len(self.cmd_history)

    def on_enter(self, _):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        if self.wiz:
            self.wizard_input(text)
            return
        if not text.lower().startswith(("/key", "/tg token", "/provider add")):
            self.cmd_history.append(text)
        self.cmd_idx = len(self.cmd_history)
        if text.startswith("/"):
            self.command(text)
        elif self.busy:
            self.write("Подожди, ответ ещё идёт (остановить: /stop).\n", "dim")
        else:
            self.ask(text)

    # ---------- команды ----------
    def command(self, text):
        parts = text[1:].split(maxsplit=1)
        cmd = parts[0].lower() if parts else ""
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "help":
            self.write(HELP + "\n", "dim")
        elif cmd == "new":
            save_chat(self.chat)
            self.chat = new_chat(self.cfg["model"])
            self.clear_screen()
            self.write("Новый диалог.\n\n", "dim")
        elif cmd == "clear":
            self.clear_screen()
        elif cmd == "stop":
            self.stop()
        elif cmd == "retry":
            self.retry()
        elif cmd == "edit":
            if arg:
                self.retry(arg)
            else:
                last = next((m for m in reversed(self.chat["messages"]) if m["role"] == "user"), None)
                if not last:
                    self.write("Нечего править: в диалоге нет сообщений.\n\n", "err")
                else:
                    self.entry.delete(0, "end")
                    self.entry.insert(0, "/edit " + last["content"])
                    self.write("Исправь текст в строке ввода и нажми Enter.\n\n", "dim")
        elif cmd == "usage":
            sub = arg.split(maxsplit=1)
            word = sub[0].lower() if sub else ""
            if word == "limit":
                v = sub[1].strip().lower() if len(sub) > 1 else ""
                lim = 0 if v in ("off", "0", "нет") else tokens.parse_amount(v)
                if lim is None:
                    self.write("Пример: /usage limit 200k  или  /usage limit off\n\n", "err")
                else:
                    self.cfg["daily_limit"] = lim
                    save_cfg(self.cfg)
                    self.write(f"Дневной лимит: {tokens.short(lim) if lim else 'выключен'}\n\n", "dim")
            elif word == "reset":
                self.tokens.reset()
                self.write("Статистика расхода очищена.\n\n", "dim")
            else:
                self.write(self.tokens.report(self.daily_limit()) + "\n\n", "dim")
        elif cmd == "theme":
            self.theme_cmd(arg)
        elif cmd == "tray":
            self.tray_cmd(arg)
        elif cmd == "vault":
            self.write(vault.status() + "\n\n", "dim")
        elif cmd == "history":
            self.list_cache = list_chats()
            if not self.list_cache:
                self.write("Сохранённых диалогов нет.\n\n", "dim")
            for i, c in enumerate(self.list_cache, 1):
                d = time.strftime("%d.%m %H:%M", time.localtime(c.get("created", 0)))
                self.write(f"  {i:>2}. {d}  {c.get('model', '?'):<16} {c['title']}\n", "dim")
            self.write("\n")
        elif cmd in ("load", "del"):
            if not arg.isdigit() or not (1 <= int(arg) <= len(self.list_cache)):
                self.write("Сначала /history, потом укажи номер.\n\n", "err")
            else:
                c = self.list_cache[int(arg) - 1]
                if cmd == "load":
                    save_chat(self.chat)
                    self.chat = c
                    self.cfg["model"] = c.get("model", self.cfg["model"])
                    self.replay_chat()
                else:
                    (CHATS_DIR / f"{c['id']}.json").unlink(missing_ok=True)
                    for m in c.get("messages", []):
                        for img in m.get("images") or []:
                            (IMAGES_DIR / Path(img).name).unlink(missing_ok=True)
                    self.list_cache.pop(int(arg) - 1)
                    self.write("Удалено. Номера в списке сдвинулись, вызови /history.\n\n", "dim")
        elif cmd == "models":
            self.write("Запрашиваю список моделей...\n", "dim")
            threading.Thread(target=self.fetch_models, daemon=True).start()
        elif cmd == "model":
            if not arg:
                for i, m in enumerate(self.known_models, 1):
                    mark = "*" if m == self.cfg["model"] else " "
                    self.write(f" {mark}{i:>2}. {m}{self.name_suffix(m)}\n", "dim")
                self.write("Сменить: /model имя  или  /model номер\n\n", "dim")
            else:
                if arg.isdigit() and 1 <= int(arg) <= len(self.known_models):
                    arg = self.known_models[int(arg) - 1]
                elif arg.startswith("!"):
                    arg = arg[1:].strip()
                    if not arg:
                        self.write("Использование: /model !id-модели\n\n", "err")
                        return
                    extra = self.cfg.setdefault("extra_models", [])
                    if arg not in extra:
                        extra.append(arg)
                    if arg not in self.known_models:
                        self.known_models.append(arg)
                else:
                    found = resolve_model(arg, self.known_models, self.model_names)
                    if found:
                        arg = found
                    elif self.models_loaded:
                        self.write(f"Модели «{arg}» нет в списке сервера. Смотри /model или /models.\n\n", "err")
                        return
                self.cfg["model"] = arg
                self.chat["model"] = arg
                save_cfg(self.cfg)
                self.write(f"Модель: {arg}\n\n", "dim")
        elif cmd == "system":
            self.cfg["system"] = arg
            save_cfg(self.cfg)
            self.write("Системный промпт " + ("задан.\n\n" if arg else "сброшен.\n\n"), "dim")
        elif cmd == "stream":
            self.cfg["stream"] = arg.lower() in ("on", "1", "true", "да")
            save_cfg(self.cfg)
            self.write(f"stream: {'on' if self.cfg['stream'] else 'off'}\n\n", "dim")
        elif cmd == "ctx":
            if arg.isdigit() and int(arg) > 0:
                self.cfg["max_context"] = int(arg)
                save_cfg(self.cfg)
                self.write(f"В API уходит последних сообщений: {arg}\n\n", "dim")
            else:
                self.write("Нужно число, например /ctx 10\n\n", "err")
        elif cmd == "steps":
            if arg.isdigit() and 0 <= int(arg) <= 1000:
                self.cfg["max_steps"] = int(arg)
                save_cfg(self.cfg)
                if int(arg) == 0:
                    self.write("Раундов инструментов без лимита (0). Следи за расходом токенов!\n\n", "dim")
                else:
                    self.write(f"Максимум раундов инструментов: {arg}\n\n", "dim")
            else:
                self.write("Нужно число от 0 до 1000 (0 = без лимита), например /steps 8\n\n", "err")
        elif cmd == "think":
            model = self.cfg["model"]
            levels = think_levels(model)
            lv = arg.lower()
            if not arg:
                cur = self.cfg["think"].get(model, "default")
                self.write(f"{model} ({model_family(model)}): сейчас {cur}\n"
                           f"Уровни: {', '.join(levels)}, default (не отправлять параметр)\n"
                           f"Сменить: /think уровень\n\n", "dim")
            elif lv == "default":
                self.cfg["think"].pop(model, None)
                save_cfg(self.cfg)
                self.write("Уровень раздумий: default.\n\n", "dim")
            elif lv in levels:
                self.cfg["think"][model] = lv
                self.no_think.discard(model)
                save_cfg(self.cfg)
                self.write(f"Раздумья для {model}: {lv}\n\n", "dim")
            else:
                self.write(f"Для этой модели доступно: {', '.join(levels)}, default\n\n", "err")
        elif cmd == "stt":
            parts = arg.split(maxsplit=1)
            if len(parts) == 2 and parts[0].lower() in ("model", "lang"):
                self.cfg["stt_" + parts[0].lower()] = parts[1].strip()
                save_cfg(self.cfg)
                self.write(f"Готово: {parts[0].lower()} = {parts[1].strip()}\n\n", "dim")
            else:
                self.write(f"Whisper: модель {self.cfg['stt_model']}, язык {self.cfg['stt_lang']}\n"
                           "Сменить: /stt model small | /stt lang auto\n\n", "dim")
        elif cmd == "tg":
            self.tg_cmd(arg)
        elif cmd == "provider":
            self.provider_cmd(arg)
        elif cmd == "key":
            if arg:
                self.cfg["api_key"] = arg
                save_cfg(self.cfg)
                self.write("Ключ сохранён. Загружаю модели этого ключа...\n", "dim")
                threading.Thread(target=self.fetch_models, args=(False,), daemon=True).start()
            else:
                self.write("Использование: /key tc_live_...\n\n", "err")
        elif cmd == "tools":
            if not arg:
                self.write(f"tools: {'on' if self.cfg['tools'] else 'off'}  (/tools on|off)\n\n", "dim")
            elif arg.lower() in ("on", "1", "true", "да"):
                self.cfg["tools"] = True
                save_cfg(self.cfg)
                self.write("Подключаю MCP-серверы (первый запуск может занять до минуты)...\n", "dim")
                threading.Thread(target=self.connect_mcp, daemon=True).start()
            else:
                self.cfg["tools"] = False
                save_cfg(self.cfg)
                self.write("Инструменты выключены.\n\n", "dim")
        elif cmd == "mcp":
            self.write(self.mcp.describe() + "\n\n", "dim")
        elif cmd == "approve":
            if arg in ("ask", "smart", "auto"):
                self.cfg["approve"] = arg
                save_cfg(self.cfg)
                self.write(f"Режим разрешений: {arg}\n\n", "dim")
            else:
                self.write(f"Сейчас: {self.cfg['approve']}. Варианты: ask, smart, auto\n\n", "dim")
        elif cmd in ("exit", "quit"):
            self.quit_app()
            return
        else:
            self.write("Неизвестная команда. /help\n\n", "err")
        self.update_header()

    def provider_cmd(self, arg):
        provs = self.cfg["providers"]
        parts = arg.split()
        if not parts:
            self.write("Подключённые:\n", "dim")
            for n, pr in provs.items():
                mark = "*" if n == self.cfg["provider"] else " "
                if pr.get("api_key"):
                    key = "ключ есть"
                elif is_local(pr.get("api_base", "")):
                    key = "ключ не нужен"
                else:
                    key = "нет ключа"
                self.write(f" {mark} {n:<12} {pr.get('api_base', '')}  ({key})\n", "dim")
            free = [n for n in PRESETS if n not in provs]
            if free:
                self.write("Пресеты: " + ", ".join(free) + "\n", "dim")
            self.write("Сменить: /provider имя | добавить: /provider add | удалить: /provider del имя\n\n", "dim")
            return
        sub = parts[0].lower()
        if sub == "add":
            self.provider_add(parts[1:])
        elif sub == "del" and len(parts) >= 2:
            name = parts[1]
            if name not in provs or name == self.cfg["provider"]:
                self.write("Удалить можно только существующий неактивный профиль.\n\n", "err")
                return
            del provs[name]
            save_cfg(self.cfg)
            self.write(f"Профиль {name} удалён.\n\n", "dim")
        else:
            name = next((n for n in provs if n.lower() == arg.strip().lower()), None)
            if name:
                self.switch_provider(name)
            else:
                self.write("Нет такого профиля. Список: /provider\n\n", "err")

    def provider_add(self, args):
        if not args:
            self.wizard_start()
            return
        names = list(PRESETS)
        first = args[0].lower()
        if first.isdigit() and 1 <= int(first) <= len(names):
            first = names[int(first) - 1]
        if first in PRESETS:
            self.add_provider(first, PRESETS[first][0], args[1] if len(args) > 1 else "")
        elif len(args) >= 2 and args[1].lower().startswith(("http://", "https://")):
            self.add_provider(args[0], args[1], args[2] if len(args) > 2 else "")
        else:
            self.write("Формат: /provider add пресет [ключ]  или  /provider add имя адрес [ключ]\n"
                       "Пресеты: " + ", ".join(names) + "\n\n", "err")

    def add_provider(self, name, base, key=""):
        provs = self.cfg["providers"]
        base = base.strip().rstrip("/")
        if name in provs:
            self.write(f"Провайдер «{name}» уже есть. Переключись: /provider {name}\n\n", "err")
            return
        if not base.lower().startswith(("http://", "https://")):
            self.write("Адрес должен начинаться с http:// или https://\n\n", "err")
            return
        provs[name] = {"api_base": base, "api_key": key, "model": "",
                       "models": [], "extra_models": []}
        save_cfg(self.cfg)
        self.write(f"Добавлен {name} ({base}).\n", "dim")
        self.switch_provider(name)

    def wizard_start(self):
        self.write("Выбери провайдера:\n", "dim")
        for i, (n, (base, desc)) in enumerate(PRESETS.items(), 1):
            self.write(f"  {i:>2}. {n:<11} {desc}\n", "dim")
        self.write("Введи номер, название пресета или свой адрес API (https://.../v1).\n"
                   "/cancel - отмена\n", "dim")
        self.wiz = {"step": "pick"}

    def wizard_ask_key(self):
        w = self.wiz
        if w["name"] in self.cfg["providers"]:
            self.write(f"Провайдер «{w['name']}» уже есть. Переключись: /provider {w['name']}\n\n", "err")
            self.wiz = None
            return
        w["step"] = "key"
        self.entry.configure(show="*")
        if is_local(w["base"]):
            self.write("Ключ для локального сервера не нужен. Введи - чтобы пропустить:\n", "dim")
        else:
            self.write("Введи API-ключ (символы скрыты, - чтобы пропустить):\n", "dim")

    def wizard_input(self, text):
        w = self.wiz
        if text.lower() in ("/cancel", "отмена"):
            self.wiz = None
            self.entry.configure(show="")
            self.write("Отменено.\n\n", "dim")
            return
        if w["step"] == "pick":
            names = list(PRESETS)
            key = text.strip().lower()
            if key.isdigit() and 1 <= int(key) <= len(names):
                key = names[int(key) - 1]
            if key in PRESETS:
                w["name"], w["base"] = key, PRESETS[key][0]
                self.wizard_ask_key()
            elif text.lower().startswith(("http://", "https://")):
                w["base"] = text.strip().rstrip("/")
                w["step"] = "name"
                self.write("Как назвать провайдера? Одно слово, например myproxy:\n", "dim")
            else:
                self.write("Не понял. Нужен номер из списка, название пресета или адрес https://...\n", "err")
        elif w["step"] == "name":
            name = text.split()[0]
            if name in self.cfg["providers"]:
                self.write("Такое имя уже есть, введи другое:\n", "err")
                return
            w["name"] = name
            self.wizard_ask_key()
        elif w["step"] == "key":
            self.entry.configure(show="")
            key = "" if text.strip() == "-" else text.strip()
            self.wiz = None
            self.add_provider(w["name"], w["base"], key)

    def switch_provider(self, name):
        save_chat(self.chat)
        save_cfg(self.cfg)  # сохраняет текущий профиль
        pr = self.cfg["providers"][name]
        self.cfg["provider"] = name
        self.cfg["api_base"] = pr.get("api_base") or ""
        self.cfg["api_key"] = pr.get("api_key") or ""
        self.cfg["model"] = pr.get("model") or ""
        self.cfg["models"] = list(pr.get("models") or [])
        self.cfg["extra_models"] = list(pr.get("extra_models") or [])
        save_cfg(self.cfg)
        self.known_models = list(dict.fromkeys(self.cfg["models"] + self.cfg["extra_models"]))
        self.model_names = {}
        self.models_loaded = False
        self.chat = new_chat(self.cfg["model"])
        self.clear_screen()
        self.write(f"Провайдер: {name} ({self.cfg['api_base']})\n", "dim")
        if key_ok(self.cfg):
            self.write("Загружаю модели...\n", "dim")
            threading.Thread(target=self.fetch_models, args=(False,), daemon=True).start()
        else:
            self.write("Ключа нет. Введи: /key твой_ключ\n\n", "err")
        self.update_header()

    def tg_start(self):
        self.tg_stop()
        self.tg = tg_bot.TgBot(self.cfg["tg_token"], self.cfg["tg_user_id"],
                               lambda t: self.q.put(("tg_msg", t)),
                               self.cfg["tg_proxy"] or None)
        self.tg.on_paired = lambda uid: self.q.put(("tg_paired", uid))
        self.tg.on_photo = self.tg_photo_cb
        self.tg.stt = lambda path: stt.transcribe(
            path, self.cfg["stt_model"], self.cfg["stt_lang"])
        self.tg.start()
        if not self.cfg["tg_user_id"]:
            code = self.tg.new_code()
            self.write(f"Привязка Telegram: отправь своему боту код {code} (действует 10 минут).\n\n",
                       "accent")

    def tg_stop(self):
        if self.tg:
            self.tg.stop()
            self.tg = None

    def tg_cmd(self, arg):
        parts = arg.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        val = parts[1].strip() if len(parts) > 1 else ""
        if sub == "token" and val:
            self.cfg["tg_token"] = val
            save_cfg(self.cfg)
            self.write("Токен бота сохранён. Дальше: /tg on\n\n", "dim")
        elif sub == "user" and val.isdigit():
            self.cfg["tg_user_id"] = int(val)
            save_cfg(self.cfg)
            if self.tg:
                self.tg_start()
            self.write(f"Бот будет слушаться только ID {val}.\n\n", "dim")
        elif sub == "proxy":
            self.cfg["tg_proxy"] = "" if val.lower() in ("", "off") else val
            save_cfg(self.cfg)
            if self.tg:
                self.tg_start()
            self.write(f"Прокси для Telegram: {self.cfg['tg_proxy'] or 'нет'}\n\n", "dim")
        elif sub == "bind":
            if not self.cfg["tg_token"]:
                self.write("Сначала: /tg token ТОКЕН_ОТ_BOTFATHER\n\n", "err")
            else:
                self.cfg["tg_user_id"] = 0
                self.cfg["tg_enabled"] = True
                save_cfg(self.cfg)
                self.tg_start()
        elif sub == "unbind":
            self.cfg["tg_user_id"] = 0
            save_cfg(self.cfg)
            self.tg_stop()
            self.write("Привязка снята, бот остановлен. Новая привязка: /tg bind\n\n", "dim")
        elif sub == "on":
            if not self.cfg["tg_token"]:
                self.write("Сначала: /tg token ТОКЕН_ОТ_BOTFATHER\n\n", "err")
            else:
                self.cfg["tg_enabled"] = True
                save_cfg(self.cfg)
                self.tg_start()
                self.write("Бот запускается. Через пару секунд проверь /tg\n\n", "dim")
        elif sub == "off":
            self.cfg["tg_enabled"] = False
            save_cfg(self.cfg)
            self.tg_stop()
            self.write("Бот выключен.\n\n", "dim")
        else:
            uid = self.cfg["tg_user_id"]
            lines = [f"Telegram: {'включён' if self.tg else 'выключен'}"
                     + (f", бот @{self.tg.username}" if self.tg and self.tg.username else ""),
                     f"Токен: {'есть' if self.cfg['tg_token'] else 'нет'}, "
                     f"разрешённый ID: {uid or 'не задан'}"]
            if self.tg and not uid:
                lines.append("Бот не привязан. Новый код: /tg bind")
            if self.tg and self.tg.error:
                lines.append(f"Ошибка: {self.tg.error}")
            self.write("\n".join(lines) + "\n\n", "dim")

    def on_tg_message(self, text):
        text = text.strip()
        if not text or not self.tg:
            return
        if text.startswith("/"):
            parts = text.split(maxsplit=1)
            parts[0] = parts[0].split("@")[0]
            text = " ".join(parts)
            name = parts[0][1:].lower()
            if name == "start":
                self.tg.send("Готов. Пиши задачу обычным текстом, например: включи ютуб. "
                             "Команды: /help")
                return
            if name in ("exit", "quit", "key", "tg", "approve"):
                self.tg.send("Эта команда доступна только в окне программы.")
                return
            if name == "usage" and len(parts) > 1 and parts[1].lower().startswith(("limit", "reset")):
                self.tg.send("Лимит и сброс статистики меняются только в окне программы.")
                return
            if name in ("retry", "edit"):
                if name == "edit" and len(parts) < 2:
                    self.tg.send("Использование: /edit новый текст сообщения")
                    return
                if self.busy:
                    self.tg.send("Предыдущий запрос ещё выполняется. Остановить: /stop")
                    return
                self.tg_capture = None
                self.tg_origin = True
                self.retry(parts[1] if name == "edit" else None, from_tg=True)
                if not self.busy:
                    self.tg_origin = False
                    self.tg.send("Не отправлено: " + (self.refusal or "в диалоге нет сообщения."))
                return
            if name == "provider" and len(parts) > 1 and parts[1].lower().startswith(("add", "del")):
                self.tg.send("Добавлять и удалять провайдеров можно только в окне программы.")
                return
            self.tg_origin = False
            self.write(f"[telegram] {text}\n", "accent")
            self.tg_capture = []
            self.tg_cap_t = time.time()
            self.tg_cap_deadline = time.time() + 90
            self.command(text)
            return
        if self.busy:
            self.tg.send("Подожди, предыдущий запрос ещё выполняется. Остановить: /stop")
            return
        self.tg_capture = None
        self.tg_origin = True
        self.write("[telegram] ", "accent")
        self.ask(text)
        if not self.busy:
            self.tg_origin = False
            self.tg.send("Не отправлено: " + (self.refusal or "проверь ключ и модель (/provider, /model)."))

    def tg_photo_cb(self, caption, raw, ext):
        # вызывается из потока бота: сохраняем картинку и передаём в главный поток
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex[:12] + ext
        (IMAGES_DIR / name).write_bytes(raw)
        self.q.put(("tg_photo", (caption, name)))

    def on_tg_photo(self, caption, name):
        if not self.tg:
            return
        if self.busy:
            self.tg.send("Подожди, предыдущий запрос ещё выполняется. Остановить: /stop")
            return
        self.tg_capture = None
        self.tg_origin = True
        self.write("[telegram] [фото] ", "accent")
        self.ask(caption or "Опиши, что на изображении.", images=[name])
        if not self.busy:
            self.tg_origin = False
            self.tg.send("Не отправлено: " + (self.refusal or "проверь ключ и модель (/provider, /model)."))

    def tg_flush(self):
        # отправляет в Telegram вывод команд, выполненных из Telegram
        if self.tg_capture is None:
            return
        now = time.time()
        if self.tg_capture and now - self.tg_cap_t >= 1.2:
            if self.tg:
                self.tg.send("".join(self.tg_capture))
            self.tg_capture = []
        if now > self.tg_cap_deadline and not self.tg_capture:
            self.tg_capture = None

    def name_suffix(self, m):
        n = self.model_names.get(m)
        return f"  ({n})" if n and n != m else ""

    def fetch_models(self, silent=False):
        try:
            r = requests.get(self.cfg["api_base"].rstrip("/") + "/models",
                             headers={"Authorization": f"Bearer {self.cfg['api_key'] or 'none'}"},
                             timeout=20)
            r.raise_for_status()
            ids, names = [], {}
            for m in r.json().get("data", []):
                if isinstance(m, dict) and m.get("id"):
                    ids.append(m["id"])
                    nm = m.get("name") or m.get("display_name")
                    if nm:
                        names[m["id"]] = nm
            ids = sorted(dict.fromkeys(ids))
            self.q.put(("models", (ids, names, silent)))
        except Exception as ex:
            if not silent:
                self.q.put(("error", f"Не удалось получить список: {ex}"))

    # ---------- запрос ----------
    def daily_limit(self):
        try:
            return max(0, int(self.cfg.get("daily_limit") or 0))
        except (TypeError, ValueError):
            return 0

    def over_limit(self):
        lim = self.daily_limit()
        return lim > 0 and self.tokens.today_total() >= lim

    def check_ready(self):
        # False и причина в self.refusal, если отправлять нельзя
        self.refusal = ""
        if not key_ok(self.cfg):
            self.refusal = "Сначала задай ключ: /key tc_live_..."
        elif not self.cfg["model"]:
            self.refusal = "Сначала выбери модель: /model номер"
        elif self.over_limit():
            self.refusal = (f"Дневной лимит токенов исчерпан ({tokens.short(self.tokens.today_total())} "
                            f"из {tokens.short(self.daily_limit())}). "
                            "Изменить: /usage limit N или /usage limit off")
        if self.refusal:
            self.write(self.refusal + "\n\n", "err")
            return False
        return True

    def api_messages(self):
        # Сообщения для API: без служебных полей; картинки только из последних сообщений
        window = self.chat["messages"][-self.cfg["max_context"]:]
        keep, seen = set(), 0
        for i in range(len(window) - 1, -1, -1):
            if window[i].get("images"):
                if seen < MAX_IMAGE_MSGS:
                    keep.add(i)
                seen += 1
        msgs = [msg_to_api(m, i in keep) for i, m in enumerate(window)]
        if self.cfg["system"]:
            msgs = [{"role": "system", "content": self.cfg["system"]}] + msgs
        return msgs

    def ask(self, text, images=None):
        if not self.check_ready():
            return
        msg = {"role": "user", "content": text}
        if images:
            msg["images"] = list(images)
        self.chat["messages"].append(msg)
        if self.chat["title"] == "Новый диалог":
            self.chat["title"] = text[:40]
        self.write(f"> {text}\n", "user")
        if images:
            self.write(f"  [изображений: {len(images)}]\n", "dim")
        self.write("\n")
        self.busy = True
        self.reply = ""
        self.renderer = Renderer(self.write)
        self.gen += 1
        ctx = {"gen": self.gen, "chat_id": self.chat["id"], "title": self.chat["title"],
               "provider": self.cfg["provider"], "model": self.cfg["model"]}
        self.update_header()
        threading.Thread(target=self.worker, args=(self.api_messages(), ctx), daemon=True).start()

    def stop(self):
        if not self.busy:
            self.write("Сейчас нечего останавливать.\n\n", "dim")
            return
        self.gen += 1  # всё, что придёт от остановленного запроса, игнорируется
        try:
            if self.cur_resp is not None:
                self.cur_resp.close()
        except Exception:
            pass
        if self.tg:
            self.tg.cancel_pending()
        if self.renderer:
            self.renderer.finish()
        partial = self.reply.strip()
        self.chat["messages"].append({"role": "assistant",
                                      "content": (partial + "\n" if partial else "") + "[остановлено]"})
        save_chat(self.chat)
        self.write("[остановлено]\n\n", "dim")
        self.busy = False
        self.update_header()
        if self.tg_origin and self.tg:
            self.tg.send("Остановлено.")
        self.tg_origin = False

    def retry(self, new_text=None, from_tg=False):
        # Повторяет последнее сообщение пользователя; с new_text - заменяет его (правка)
        self.refusal = ""
        if self.busy:
            self.write("Ответ ещё идёт. Сначала /stop.\n\n", "err")
            return
        msgs = self.chat["messages"]
        idx = next((i for i in range(len(msgs) - 1, -1, -1) if msgs[i]["role"] == "user"), None)
        if idx is None:
            self.write("Нечего повторять: в диалоге нет сообщений.\n\n", "err")
            return
        if not self.check_ready():
            return
        last = msgs[idx]
        text = new_text or last["content"]
        images = last.get("images")
        del msgs[idx:]
        if idx == 0:
            self.chat["title"] = "Новый диалог"
        self.replay_chat()
        if from_tg:
            self.write("[telegram] ", "accent")
        self.ask(text, images)

    def connect_mcp(self):
        try:
            self.mcp.start(self.cfg["mcp_servers"])
            self.q.put(("status", self.mcp.describe() + "\n\n"))
        except Exception as ex:
            self.q.put(("error", f"MCP: {ex}"))

    def confirm(self, name, args):
        mode = self.cfg["approve"]
        if mode == "auto" or (mode == "smart" and self.mcp.readonly.get(name)):
            return True
        if self.tg_origin and self.tg:
            return self.tg.confirm("Разрешить вызов?\n" + name + "\n" +
                                   json.dumps(args, ensure_ascii=False, indent=1)[:1200])
        ev, box = threading.Event(), {}
        self.q.put(("confirm", (name, args, ev, box)))
        ev.wait()
        return box.get("ok", False)

    def http_error(self, r):
        hint = ""
        if r.status_code in (400, 404, 422) and "model" in r.text.lower():
            hint = "\nПохоже, неверный id модели. Выполни /models и выбери: /model номер"
        return f"HTTP {r.status_code}: {r.text[:300]}{hint}"

    def emit(self, ctx, kind, val):
        # сообщение из рабочего потока; poll() отбросит его, если запрос уже остановлен
        self.q.put((kind, val, ctx["gen"]) if ctx else (kind, val))

    def emit_usage(self, ctx, usage, msgs, reply):
        # записывает расход токенов; без usage от сервера - оценка по длине текста
        est = False
        p = c = 0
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
        self.tokens.add(ctx["provider"], ctx["model"], ctx["chat_id"], ctx["title"], p, c, est)
        self.q.put(("hdr", None))

    def _post(self, msgs, stream, tools=None, ctx=None):
        model = self.cfg["model"]
        extra = {} if model in self.no_think else \
            think_params(model, self.cfg["think"].get(model))
        base = self.cfg["api_base"].rstrip("/")
        url = base + "/chat/completions"
        headers = {"Authorization": f"Bearer {self.cfg['api_key'] or 'none'}",
                   "Content-Type": "application/json"}

        def send(ex, with_usage):
            body = {"model": model, "messages": msgs, "stream": stream}
            if stream and with_usage:
                body["stream_options"] = {"include_usage": True}  # точный расход токенов в потоке
            if tools:
                body["tools"] = tools
            body.update(ex)
            return requests.post(url, headers=headers, json=body,
                                 stream=stream, timeout=(15, 300))

        use_so = stream and base not in self.no_stream_opts
        r = send(extra, use_so)
        if r.status_code not in (400, 422):
            return r
        tries = []
        if use_so:
            tries.append(("so", extra))
        if extra:
            tries.append(("think", {}))
        for kind, ex in tries:
            r2 = send(ex, False)
            if r2.status_code == 200:
                r.close()
                if kind == "so":
                    self.no_stream_opts.add(base)  # сервер не знает stream_options: дальше без них
                else:
                    self.no_think.add(model)
                    self.emit(ctx, "status", "Эта модель не приняла параметры раздумий, "
                                             "отправляю без них. (/think уровень - попробовать снова)\n")
                return r2
            r2.close()
        return r

    def worker_tools(self, msgs, ctx):
        gen = ctx["gen"]
        try:
            if not self.mcp.ready:
                self.emit(ctx, "status", "Подключаю MCP-серверы...\n")
                self.mcp.start(self.cfg["mcp_servers"])
            tools = self.mcp.tools or None
            if not tools:
                self.emit(ctx, "status", "MCP-инструменты недоступны (см. /mcp), отвечаю без них.\n")
            msgs = list(msgs)
            step = 0
            while self.cfg["max_steps"] == 0 or step < self.cfg["max_steps"]:
                if self.gen != gen:
                    return
                if self.over_limit():
                    self.emit(ctx, "chunk", "\n[дневной лимит токенов исчерпан, /usage]\n")
                    self.emit(ctx, "done", None)
                    return
                step += 1
                r = self._post(msgs, False, tools, ctx)
                if r.status_code != 200:
                    self.emit(ctx, "error", self.http_error(r))
                    return
                j = r.json()
                msg = j["choices"][0]["message"]
                text = msg.get("content") or ""
                calls = msg.get("tool_calls") or []
                self.emit_usage(ctx, j.get("usage"), msgs, text)
                if self.gen != gen:
                    return
                if text:
                    self.emit(ctx, "chunk", text + ("\n" if calls else ""))
                if not calls:
                    self.emit(ctx, "done", None)
                    return
                msgs.append({"role": "assistant", "content": text, "tool_calls": calls})
                for c in calls:
                    if self.gen != gen:
                        return
                    name = c["function"]["name"]
                    try:
                        args = json.loads(c["function"].get("arguments") or "{}")
                    except Exception:
                        args = {}
                    self.emit(ctx, "toolcall", f"{name} {json.dumps(args, ensure_ascii=False)[:200]}")
                    if not self.confirm(name, args) or self.gen != gen:
                        result = "Пользователь отклонил этот вызов."
                    else:
                        try:
                            result = self.mcp.call(name, args)
                        except Exception as ex:
                            result = f"Ошибка вызова: {ex}"
                    msgs.append({"role": "tool", "tool_call_id": c["id"], "content": result})
                imgs = self.mcp.pop_images()
                if imgs:
                    # результат инструмента не может нести картинку: отдаём её следующим сообщением
                    parts = [{"type": "text", "text": "Изображение из результата инструмента."}]
                    parts += [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                              for mime, b64 in imgs[:MAX_IMAGE_MSGS]]
                    msgs.append({"role": "user", "content": parts})
            self.emit(ctx, "chunk", "\n[достигнут лимит шагов]\n")
            self.emit(ctx, "done", None)
        except Exception as ex:
            if self.gen == gen:
                self.emit(ctx, "error", str(ex))

    def worker(self, msgs, ctx):
        if self.cfg["tools"]:
            return self.worker_tools(msgs, ctx)
        gen = ctx["gen"]
        stream = self.cfg["stream"]
        started, usage, text = False, None, ""
        try:
            r = self._post(msgs, stream, ctx=ctx)
            self.cur_resp = r
            if r.status_code != 200:
                self.emit(ctx, "error", self.http_error(r))
                return
            started = True
            if stream:
                r.encoding = "utf-8"
                for line in r.iter_lines(decode_unicode=True):
                    if self.gen != gen:
                        break
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except Exception:
                        continue
                    if isinstance(obj, dict) and obj.get("usage"):
                        usage = obj["usage"]
                    try:
                        delta = obj["choices"][0].get("delta", {})
                    except Exception:
                        continue
                    if delta.get("content"):
                        text += delta["content"]
                        self.emit(ctx, "chunk", delta["content"])
            else:
                j = r.json()
                text = j["choices"][0]["message"].get("content") or ""
                usage = j.get("usage")
                self.emit(ctx, "chunk", text)
            self.emit(ctx, "done", None)
        except Exception as ex:
            if self.gen == gen:
                self.emit(ctx, "error", str(ex))
        finally:
            if started:
                self.emit_usage(ctx, usage, msgs, text)

    def poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind, val = item[0], item[1]
                if kind == "tray":
                    self.on_tray_event(val, item[2] if len(item) > 2 else None)
                    continue
                if len(item) > 2 and item[2] != self.gen:
                    continue  # ответ уже остановленного запроса
                if kind == "chunk":
                    self.reply += val
                    self.renderer.feed(val)
                elif kind == "done":
                    self.renderer.finish()
                    self.write("\n")
                    self.chat["messages"].append({"role": "assistant", "content": self.reply})
                    save_chat(self.chat)
                    self.busy = False
                    self.update_header()
                    if self.tg_origin and self.tg:
                        self.tg.send(self.reply or "(пустой ответ)")
                    self.tg_origin = False
                elif kind == "error":
                    if self.renderer:
                        self.renderer.finish()
                    self.write(f"[ошибка] {val}\n\n", "err")
                    # убираем неотвеченный вопрос, чтобы можно было повторить
                    if self.busy and self.chat["messages"] and \
                            self.chat["messages"][-1]["role"] == "user":
                        self.chat["messages"].pop()
                    self.busy = False
                    self.update_header()
                    if self.tg_origin and self.tg:
                        self.tg.send(f"Ошибка: {val}")
                    self.tg_origin = False
                elif kind == "hdr":
                    self.update_header()
                elif kind == "tg_msg":
                    self.on_tg_message(val)
                elif kind == "tg_photo":
                    self.on_tg_photo(*val)
                elif kind == "tg_paired":
                    self.cfg["tg_user_id"] = int(val)
                    save_cfg(self.cfg)
                    self.write(f"Telegram привязан (ID {val}). Бот слушается только тебя.\n\n", "accent")
                elif kind == "toolcall":
                    if self.renderer:
                        self.renderer.finish()
                    self.write(f"[tool] {val}\n", "accent")
                    if self.tg_origin and self.tg:
                        self.tg.send(f"[tool] {val[:150]}")
                elif kind == "status":
                    self.write(val, "dim")
                elif kind == "confirm":
                    name, args, ev, box = val
                    txt = json.dumps(args, ensure_ascii=False, indent=2)[:1200]
                    box["ok"] = messagebox.askyesno("Разрешить вызов?", f"{name}\n\n{txt}")
                    ev.set()
                elif kind == "models":
                    ids, names, silent = val
                    if ids:
                        self.known_models = ids + [m for m in self.cfg.get('extra_models', []) if m not in ids]
                        self.cfg["models"] = ids
                        self.model_names = names
                        self.models_loaded = True
                        fixed = resolve_model(self.cfg["model"], self.known_models, names)
                        if fixed and fixed != self.cfg["model"]:
                            self.cfg["model"] = fixed
                            self.chat["model"] = fixed
                            self.write(f"Модель заменена на id сервера: {fixed}\n\n", "dim")
                        elif not fixed:
                            msg = ("Выбери модель: /model номер" if not self.cfg["model"] else
                                   f"Модели «{self.cfg['model']}» нет на сервере. Выбери: /model")
                            self.write(msg + "\n\n", "err")
                        save_cfg(self.cfg)
                        self.update_header()
                    if not silent:
                        for i, m in enumerate(self.known_models, 1):
                            mark = "*" if m == self.cfg["model"] else " "
                            self.write(f" {mark}{i:>2}. {m}{self.name_suffix(m)}\n", "dim")
                        self.write("Сменить: /model номер\n\n", "dim")
        except queue.Empty:
            pass
        self.tg_flush()
        self.after(50, self.poll)

    def on_tray_event(self, action, arg):
        if action == "open":
            self.show_window()
        elif action == "toggle":
            self.cfg["tray"] = not self.cfg.get("tray")
            save_cfg(self.cfg)
            if self.tray:
                self.tray.refresh()
        elif action == "theme":
            self.set_theme(arg)
        elif action == "exit":
            self.quit_app()

    def on_close_request(self):
        # крестик окна: в трей (если включено /tray on и трей работает) или выход
        if self.cfg.get("tray") and self.tray:
            save_chat(self.chat)
            self.withdraw()
            if self.tray.icon:
                self.tray.refresh()
        else:
            self.quit_app()

    def quit_app(self):
        save_chat(self.chat)
        if self.tray:
            self.tray.stop()
        self.tg_stop()
        self.mcp.shutdown()
        self.destroy()


def set_app_id():
    # Отдельный AppUserModelID: Windows показывает на панели задач нашу иконку, а не значок Python
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


if __name__ == "__main__":
    set_app_id()
    App().mainloop()

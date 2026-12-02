"""Ядро DarkChat для Android: настройки, провайдеры, диалоги, запросы к API.

Здесь нет Kivy и Windows-специфики, поэтому модуль можно проверять на обычном ПК.
Формат config.json и файлов диалогов совместим с ПК-версией.
"""
import copy
import json
import os
import time
import uuid
from pathlib import Path

import requests

DEFAULT_THEME = "flame"
NEW_TITLE = "Новый диалог"

PRESETS = {
    "openai": ("https://api.openai.com/v1", "OpenAI"),
    "openrouter": ("https://openrouter.ai/api/v1", "OpenRouter"),
    "deepseek": ("https://api.deepseek.com/v1", "DeepSeek"),
    "anthropic": ("https://api.anthropic.com/v1", "Claude (OpenAI-режим)"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "Google Gemini"),
    "groq": ("https://api.groq.com/openai/v1", "Groq"),
    "mistral": ("https://api.mistral.ai/v1", "Mistral"),
    "xai": ("https://api.x.ai/v1", "xAI Grok"),
}

PROV_KEYS = ("api_base", "api_key", "model", "models", "extra_models")

DEFAULT_CFG = {
    "api_base": "https://darkapi.shop/v1",
    "api_key": "",
    "model": "",
    "models": [],
    "extra_models": [],
    "think": {},
    "provider": "darkapi",
    "providers": {},
    "stream": True,
    "max_context": 20,
    "system": "",
    "theme": DEFAULT_THEME,
    "custom": {},
    "daily_limit": 0,
    "font_size": 16,
}


def is_local(base):
    b = str(base).lower()
    return "://localhost" in b or "://127.0.0.1" in b or "://[::1]" in b


def key_ok(cfg):
    return bool(cfg.get("api_key")) or is_local(cfg.get("api_base", ""))


# ---------- хранилище ----------
class Store:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.chats_dir = self.dir / "chats"
        self.cfg_path = self.dir / "config.json"
        self.usage_path = self.dir / "usage.json"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.chats_dir.mkdir(parents=True, exist_ok=True)

    def load_cfg(self):
        cfg = copy.deepcopy(DEFAULT_CFG)
        if self.cfg_path.exists():
            try:
                saved = json.loads(self.cfg_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg.update(saved)
            except Exception:
                pass
        for k in ("models", "extra_models"):
            if not isinstance(cfg.get(k), list):
                cfg[k] = []
        if not isinstance(cfg.get("think"), dict):
            cfg["think"] = {}
        provs = cfg.get("providers")
        if not isinstance(provs, dict) or not provs:
            provs = {"darkapi": {k: cfg.get(k) for k in PROV_KEYS}}
        cfg["providers"] = provs
        if cfg.get("provider") not in provs:
            cfg["provider"] = next(iter(provs))
        # ключи/адрес/модель активного провайдера всегда берём из его профиля
        for k, v in provs[cfg["provider"]].items():
            if k in PROV_KEYS and v is not None:
                cfg[k] = v
        # config.json с ПК может содержать зашифрованные DPAPI-ключи: на телефоне их не прочитать
        for d in [cfg] + [p for p in provs.values() if isinstance(p, dict)]:
            if isinstance(d.get("api_key"), str) and d["api_key"].startswith("dpapi:"):
                d["api_key"] = ""
        return cfg

    def save_cfg(self, cfg):
        prov, name = cfg.get("providers"), cfg.get("provider")
        if isinstance(prov, dict) and name in prov:
            prov[name] = {k: cfg.get(k) for k in PROV_KEYS}
        tmp = self.cfg_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.cfg_path)

    def save_chat(self, chat):
        if not chat["messages"]:
            return
        (self.chats_dir / f"{chat['id']}.json").write_text(
            json.dumps(chat, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_chats(self):
        out = []
        for p in self.chats_dir.glob("*.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                continue
        out.sort(key=lambda c: c.get("created", 0), reverse=True)
        return out

    def delete_chat(self, chat_id):
        try:
            (self.chats_dir / f"{Path(chat_id).name}.json").unlink()
        except OSError:
            pass


def new_chat(model):
    return {"id": uuid.uuid4().hex[:8], "title": NEW_TITLE,
            "model": model, "created": time.time(), "messages": []}


# ---------- провайдеры ----------
def switch_provider(cfg, name):
    provs = cfg["providers"]
    if name not in provs:
        return False
    cur = cfg["provider"]
    if cur in provs:
        provs[cur] = {k: cfg.get(k) for k in PROV_KEYS}
    cfg["provider"] = name
    for k in PROV_KEYS:
        v = provs[name].get(k)
        cfg[k] = v if v is not None else ([] if k in ("models", "extra_models") else "")
    return True


def add_provider(cfg, name, base, key=""):
    name = "".join(ch for ch in name.strip().lower() if ch.isalnum() or ch in "-_")
    base = base.strip().rstrip("/")
    if not name:
        return None, "Укажи имя"
    if not base.startswith(("http://", "https://")):
        return None, "Адрес должен начинаться с http:// или https://"
    cfg["providers"][name] = {"api_base": base, "api_key": key.strip(), "model": "",
                              "models": [], "extra_models": []}
    return name, ""


def delete_provider(cfg, name):
    provs = cfg["providers"]
    if name not in provs or len(provs) <= 1:
        return False
    del provs[name]
    if cfg["provider"] == name:
        switch_provider(cfg, next(iter(provs)))
    return True


# ---------- раздумья (как в ПК-версии) ----------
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
    if not level:
        return {}
    fam = model_family(mid)
    if fam == "claude":
        b = CLAUDE_BUDGET.get(level)
        if not b:
            return {}
        return {"thinking": {"type": "enabled", "budget_tokens": b}, "max_tokens": b + 4096}
    if fam in ("deepseek", "glm"):
        return {"thinking": {"type": "enabled" if level == "on" else "disabled"}}
    if fam == "qwen":
        return {"enable_thinking": level == "on"}
    if level in ("low", "medium", "high"):
        return {"reasoning_effort": level}
    return {}


# ---------- запросы ----------
class Stopped(Exception):
    pass


class ApiClient:
    """Запросы к OpenAI-совместимому API. Вызывается из рабочего потока."""

    def __init__(self):
        self.no_think = set()
        self.no_stream_opts = set()
        self.resp = None

    def abort(self):
        r = self.resp
        if r is not None:
            try:
                r.close()
            except Exception:
                pass

    @staticmethod
    def http_error(r):
        hint = ""
        if r.status_code in (400, 404, 422) and "model" in r.text.lower():
            hint = "\nПохоже, неверный id модели. Открой «Модели» и выбери из списка."
        return f"HTTP {r.status_code}: {r.text[:300]}{hint}"

    def fetch_models(self, cfg):
        r = requests.get(cfg["api_base"].rstrip("/") + "/models",
                         headers={"Authorization": f"Bearer {cfg['api_key'] or 'none'}"},
                         timeout=20)
        r.raise_for_status()
        ids, names = [], {}
        for m in r.json().get("data", []):
            if isinstance(m, dict) and m.get("id"):
                ids.append(m["id"])
                nm = m.get("name") or m.get("display_name")
                if nm:
                    names[m["id"]] = nm
        return sorted(dict.fromkeys(ids)), names

    def _post(self, cfg, msgs, stream, notify=None):
        model = cfg["model"]
        extra = {} if model in self.no_think else think_params(model, cfg["think"].get(model))
        base = cfg["api_base"].rstrip("/")
        headers = {"Authorization": f"Bearer {cfg['api_key'] or 'none'}",
                   "Content-Type": "application/json"}

        def send(ex, with_usage):
            body = {"model": model, "messages": msgs, "stream": stream}
            if stream and with_usage:
                body["stream_options"] = {"include_usage": True}
            body.update(ex)
            return requests.post(base + "/chat/completions", headers=headers, json=body,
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
                    self.no_stream_opts.add(base)
                else:
                    self.no_think.add(model)
                    if notify:
                        notify("Модель не приняла параметры раздумий, отправляю без них.")
                return r2
            r2.close()
        return r

    def chat(self, cfg, msgs, on_chunk, should_stop, notify=None):
        """Возвращает (текст, usage). Бросает Exception с текстом ошибки."""
        stream = bool(cfg.get("stream"))
        text, usage = "", None
        r = self._post(cfg, msgs, stream, notify)
        self.resp = r
        try:
            if r.status_code != 200:
                raise RuntimeError(self.http_error(r))
            if stream:
                r.encoding = "utf-8"
                for line in r.iter_lines(decode_unicode=True):
                    if should_stop():
                        raise Stopped()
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
                    piece = delta.get("content")
                    if piece:
                        text += piece
                        on_chunk(piece)
            else:
                j = r.json()
                text = j["choices"][0]["message"].get("content") or ""
                usage = j.get("usage")
                on_chunk(text)
        finally:
            self.resp = None
            try:
                r.close()
            except Exception:
                pass
        return text, usage


def api_messages(cfg, chat):
    window = chat["messages"][-max(1, int(cfg.get("max_context") or 20)):]
    msgs = [{"role": m["role"], "content": m["content"]} for m in window]
    if cfg.get("system"):
        msgs = [{"role": "system", "content": cfg["system"]}] + msgs
    return msgs


def norm(x):
    return "".join(ch for ch in str(x).lower() if ch.isalnum())


def resolve_model(name, ids, names=None):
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

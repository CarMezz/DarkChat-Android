"""Telegram-пульт для DarkChat. Без сторонних библиотек (только requests).
Бот отвечает ТОЛЬКО одному пользователю (по Telegram ID), остальных игнорирует."""
import hmac
import os
import queue
import secrets
import tempfile
import threading
import time
import uuid

import requests


IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
MAX_IMAGE = 8_000_000  # байт


class TgBot:
    def __init__(self, token, user_id, on_message, proxy=None):
        self.token = token
        self.user_id = int(user_id or 0)
        self.on_message = on_message
        self.api = f"https://api.telegram.org/bot{token}/"
        self.proxies = {"http": proxy, "https": proxy} if proxy else None
        self.out = queue.Queue()
        self.pending = {}      # id кнопок подтверждения -> (Event, box)
        self.running = False
        self.error = ""
        self.username = ""
        self.pair_code = ""
        self.pair_expires = 0.0
        self.pair_fails = 0
        self.on_paired = None   # колбэк(uid) после успешной привязки
        self.stt = None         # функция(путь к аудио) -> текст
        self.on_photo = None    # колбэк(подпись, байты, расширение) для картинок

    # ---------- привязка по коду ----------
    def new_code(self, ttl=600):
        self.pair_code = secrets.token_hex(3).upper()
        self.pair_expires = time.time() + ttl
        self.pair_fails = 0
        return self.pair_code

    def _pair(self, m, uid):
        txt = (m.get("text") or "").strip().upper()

        def reply(t):
            try:
                self._call("sendMessage", {"chat_id": m["chat"]["id"], "text": t}, timeout=20)
            except Exception:
                pass

        if not self.pair_code or time.time() > self.pair_expires:
            reply("Привязка не запущена. В программе DarkChat выполни /tg bind и отправь мне код.")
        elif self.pair_fails >= 5:
            reply("Слишком много неверных попыток. Создай новый код в программе: /tg bind")
        elif hmac.compare_digest(txt.encode(), self.pair_code.encode()):
            self.user_id = uid
            self.pair_code = ""
            reply("Готово! Бот привязан к тебе. Пиши задачи обычным текстом, команды: /help")
            if self.on_paired:
                self.on_paired(uid)
        else:
            self.pair_fails += 1
            reply("Неверный код.")

    # ---------- запуск ----------
    def start(self):
        self.running = True
        threading.Thread(target=self._poll, daemon=True).start()
        threading.Thread(target=self._sender, daemon=True).start()

    def stop(self):
        self.running = False

    def _call(self, method, data=None, timeout=40):
        r = requests.post(self.api + method, json=data or {},
                          timeout=timeout, proxies=self.proxies)
        j = r.json()
        if not j.get("ok"):
            raise RuntimeError(j.get("description", "ошибка Telegram"))
        return j["result"]

    # ---------- отправка ----------
    def send(self, text):
        text = str(text).strip()
        while text:
            self.out.put(text[:4000])
            text = text[4000:]

    def _sender(self):
        while self.running:
            try:
                t = self.out.get(timeout=1)
            except queue.Empty:
                continue
            if not self.user_id:
                continue
            try:
                self._call("sendMessage", {"chat_id": self.user_id, "text": t}, timeout=20)
            except Exception as ex:
                self.error = str(ex)[:200]

    def cancel_pending(self):
        # снимает все ожидающие подтверждения (отказ), например при /stop
        for ev, box in list(self.pending.values()):
            box["ok"] = False
            ev.set()

    def confirm(self, text, timeout=300):
        # Кнопки «Разрешить / Отклонить» в Telegram; без ответа за 5 минут = отказ
        cid = uuid.uuid4().hex[:8]
        ev, box = threading.Event(), {}
        self.pending[cid] = (ev, box)
        kb = {"inline_keyboard": [[
            {"text": "Разрешить", "callback_data": f"y:{cid}"},
            {"text": "Отклонить", "callback_data": f"n:{cid}"}]]}
        try:
            self._call("sendMessage", {"chat_id": self.user_id, "text": text[:3500],
                                       "reply_markup": kb}, timeout=20)
        except Exception as ex:
            self.error = str(ex)[:200]
            self.pending.pop(cid, None)
            return False
        ok = ev.wait(timeout) and box.get("ok", False)
        self.pending.pop(cid, None)
        return ok

    # ---------- приём ----------
    def _poll(self):
        offset = None
        try:
            me = self._call("getMe")
            self.username = me.get("username", "")
            # пропускаем старые сообщения, чтобы не выполнить то, что было отправлено давно
            old = self._call("getUpdates", {"offset": -1, "timeout": 0})
            if old:
                offset = old[-1]["update_id"] + 1
            self.error = ""
        except Exception as ex:
            self.error = str(ex)[:200]
        while self.running:
            try:
                data = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
                if offset:
                    data["offset"] = offset
                for u in self._call("getUpdates", data, timeout=35):
                    offset = u["update_id"] + 1
                    self._handle(u)
                self.error = ""
            except Exception as ex:
                self.error = str(ex)[:200]
                time.sleep(5)

    def _handle(self, u):
        cq = u.get("callback_query")
        if cq:
            if cq.get("from", {}).get("id") != self.user_id:
                return
            act, _, cid = (cq.get("data") or "").partition(":")
            item = self.pending.get(cid)
            if item:
                item[1]["ok"] = (act == "y")
                item[0].set()
            try:
                self._call("answerCallbackQuery", {
                    "callback_query_id": cq["id"],
                    "text": "Разрешено" if act == "y" else "Отклонено"})
                msg = cq.get("message") or {}
                self._call("editMessageReplyMarkup", {
                    "chat_id": msg["chat"]["id"], "message_id": msg["message_id"],
                    "reply_markup": {"inline_keyboard": []}})
            except Exception:
                pass
            return
        m = u.get("message")
        if not m or m.get("chat", {}).get("type") != "private":
            return
        uid = m.get("from", {}).get("id")
        if not self.user_id:
            self._pair(m, uid)
            return
        if uid != self.user_id:
            return  # чужим не отвечаем
        text = m.get("text")
        doc = m.get("document") or {}
        if text:
            self.on_message(text)
        elif m.get("photo") or str(doc.get("mime_type") or "").startswith("image/"):
            self._photo_msg(m, doc)
        elif m.get("voice") or m.get("audio"):
            media = m.get("voice") or m.get("audio")
            if not self.stt:
                self.send("Распознавание голоса не настроено.")
            elif (media.get("duration") or 0) > 180:
                self.send("Голосовое длиннее 3 минут, запиши покороче.")
            else:
                threading.Thread(target=self._voice, args=(media["file_id"],), daemon=True).start()

    def _photo_msg(self, m, doc):
        if not self.on_photo:
            self.send("Картинки не поддерживаются.")
            return
        if m.get("photo"):
            big = m["photo"][-1]  # последний элемент - самый большой размер
            file_id, mime, size = big["file_id"], "image/jpeg", big.get("file_size") or 0
        else:
            file_id, mime, size = doc["file_id"], doc.get("mime_type"), doc.get("file_size") or 0
        if mime not in IMG_EXT:
            self.send("Этот формат не поддерживается. Пришли JPEG, PNG, WEBP или GIF.")
        elif size > MAX_IMAGE:
            self.send("Картинка больше 8 МБ.")
        else:
            caption = (m.get("caption") or "").strip()
            threading.Thread(target=self._photo, args=(file_id, caption, mime), daemon=True).start()

    def _photo(self, file_id, caption, mime):
        try:
            info = self._call("getFile", {"file_id": file_id}, timeout=20)
            url = f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}"
            r = requests.get(url, timeout=60, proxies=self.proxies)
            r.raise_for_status()
            if len(r.content) > MAX_IMAGE:
                self.send("Картинка больше 8 МБ.")
                return
            self.on_photo(caption, r.content, IMG_EXT[mime])
        except Exception as ex:
            self.send(f"Не удалось получить картинку: {ex}")

    def _voice(self, file_id):
        path = ""
        try:
            info = self._call("getFile", {"file_id": file_id}, timeout=20)
            url = f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}"
            r = requests.get(url, timeout=60, proxies=self.proxies)
            r.raise_for_status()
            suffix = os.path.splitext(info["file_path"])[1] or ".ogg"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                f.write(r.content)
                path = f.name
            self.send("Распознаю...")
            text = self.stt(path)
            if not text:
                self.send("Речь не распознана.")
                return
            self.send("Распознано: " + text)
            self.on_message(text)
        except Exception as ex:
            self.send(f"Не удалось распознать голос: {ex}")
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

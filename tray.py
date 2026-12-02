"""Иконка DarkChat в системном трее (pystray).

Левый клик - открыть окно, правый - меню. Подсказка при наведении показывает статус Telegram.
Все действия из трея уходят в основной поток через колбэки (их задаёт darkchat.py).
Если pystray или Pillow не установлены, трей просто не создаётся, программа работает как раньше.
"""
try:
    import pystray
except Exception:
    pystray = None


def available():
    return pystray is not None


class Tray:
    def __init__(self, image, get_status, get_state, on_open, on_toggle_close, on_theme, on_exit):
        """
        image            - PIL.Image для значка
        get_status()     - строка статуса Telegram (подсказка и пункт меню)
        get_state()      - dict: {"themes": [(имя, название)], "theme": имя, "close_to_tray": bool}
        on_open()        - показать окно
        on_toggle_close()- переключить «сворачивать по крестику»
        on_theme(name)   - сменить тему
        on_exit()        - закрыть программу
        """
        self.get_status, self.get_state = get_status, get_state
        self.icon = None
        self._cb = (on_open, on_toggle_close, on_theme, on_exit)
        self.image = image

    # --- меню ---
    def _theme_items(self):
        st = self.get_state()
        for name, title in st["themes"]:
            yield pystray.MenuItem(title, self._theme_action(name),
                                   checked=self._theme_checked(name), radio=True)

    # pystray считает аргументы колбэков, поэтому без значений по умолчанию: через замыкания
    def _theme_action(self, name):
        on_theme = self._cb[2]

        def action(_icon, _item):
            on_theme(name)
        return action

    def _theme_checked(self, name):
        def checked(_item):
            return self.get_state()["theme"] == name
        return checked

    def _menu(self):
        on_open, on_toggle, _on_theme, on_exit = self._cb
        return pystray.Menu(
            pystray.MenuItem("Открыть DarkChat", lambda _i, _it: on_open(), default=True),
            pystray.MenuItem(lambda _it: self.get_status(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Тема", pystray.Menu(self._theme_items)),
            pystray.MenuItem("Сворачивать в трей по крестику", lambda _i, _it: on_toggle(),
                             checked=lambda _it: self.get_state()["close_to_tray"]),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", lambda _i, _it: on_exit()),
        )

    # --- жизненный цикл ---
    def start(self):
        if not pystray or self.image is None:
            return False
        self.icon = pystray.Icon("DarkChat", self.image, self._title(), self._menu())
        self.icon.run_detached()
        return True

    def stop(self):
        icon, self.icon = self.icon, None
        if icon:
            try:
                icon.stop()
            except Exception:
                pass

    def _title(self):
        # Windows обрезает подсказку на 127 символах
        return ("DarkChat | " + self.get_status())[:127]

    def refresh(self, image=None):
        """Обновляет подсказку и меню (и значок, если передан новый)."""
        if not self.icon:
            return
        try:
            if image is not None:
                self.image = image
                self.icon.icon = image
            self.icon.title = self._title()
            self.icon.update_menu()
        except Exception:
            pass

[app]
title = DarkChat
package.name = darkchat
package.domain = org.darkchat
source.dir = .
source.include_exts = py,png,jpg,json,ttf
source.exclude_dirs = .buildozer,bin,__pycache__
# themes.py и tokens.py копируются из корня репозитория перед сборкой (см. workflow)
version = 0.2.0
requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,requests,urllib3,chardet,idna,certifi
orientation = portrait
fullscreen = 0

# иконка: положи свою картинку в android/assets/icon.png (квадрат, лучше 512x512 или 1024x1024)
icon.filename = %(source.dir)s/assets/icon.png
icon.adaptive_foreground.filename = %(source.dir)s/assets/icon_fg.png
icon.adaptive_background.filename = %(source.dir)s/assets/icon_bg.png
android.presplash_color = #0f1f2e

android.permissions = INTERNET
# фиксируем p4a: свежая master собирает с Python 3.14, с которым Kivy 2.3.0 не компилируется
p4a.branch = v2024.01.21

android.api = 33
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = False

[buildozer]
log_level = 2
warn_on_root = 0

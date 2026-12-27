
[app]

title = PayamPlus
package.name = payamplus
package.domain = org.payamplus

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,ttf,otf
source.exclude_dirs = .git,.github,__pycache__,database,.venv,venv,bin

version = 1.0.0

requirements = python3,kivy,requests,arabic-reshaper,python-bidi

orientation = portrait
fullscreen = 0

android.permissions = INTERNET
android.api = 35
android.minapi = 23
android.ndk = 25b
android.build_tools_version = 35.0.0
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

p4a.bootstrap = sdl2

[buildozer]

log_level = 2
warn_on_root = 0

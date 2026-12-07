# Buildozer configuration for Cat Maous (Android).
# Build with:  cd android && python3 build_assets.py && buildozer android debug

[app]
title = قط ماوس
package.name = catmaous
package.domain = org.catmaous
source.dir = .
source.include_exts = py,png,jpg,jpeg,atlas,json,txt,ttf
version = 1.1.0
requirements = python3,kivy==2.3.1
orientation = all
fullscreen = 1
icon.filename = %(source.dir)s/assets/icon-512.png
presplash.filename = %(source.dir)s/assets/icon-512.png
android.api = 34
android.build_tools_version = 35.0.0
android.minapi = 24
android.ndk_api = 24
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True
android.accept_sdk_license = True
p4a.branch = master

[buildozer]
log_level = 2
warn_on_root = 1

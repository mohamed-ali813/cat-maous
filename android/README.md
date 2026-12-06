# قط ماوس على أندرويد 🐾

تطبيق Kivy مستقلّ يرسم نفس القطة (شبكة بكسلات حقيقية)، ويقرأ **نفس** ملفات
الأشكال JSON الموجودة في `../skins`، فلا تحتاج إلى تعديل شيئين عند إضافة شكل.

## ما يفعله

- القطة تتجوّل على الشاشة، وتأتي إلى مكان لمس إصبعك، وتجلس، وتنام إذا تركتها.
- المس القطة نفسها فتردّ بترحيب (عيناها تصيران `^^`).
- زر الكفّ 🐾 في الأعلى يفتح قائمة الأشكال؛ الاختيار يُحفظ.
- القطّة تتبع ألوان الشكل المختار: النمط (tabby / calico / mask / tuxedo…)،
  الأذنان، لون العينين، الظلّ، إلخ.

## التشغيل على الحاسوب (تجربة سريعة)

```bash
cd android
python3 build_assets.py          # ينسخ الأشكال إلى assets/skins
pip install kivy==2.3.1
python3 main.py
```

## بناء APK

بناء APK يحتاج Android SDK/NDK، ولا يتم على هذا الجهاز بلا تلك الأدوات.
استخدم واحدا من:

```bash
# 1) buildozer محليًا (لينكس فقط)
cd android
python3 build_assets.py
pip install buildozer
buildozer android debug          # الناتج: bin/catmaous-1.1.0-*-debug.apk

# 2) عبر GitHub Actions (بلا أي إعداد محلي)
#    Actions → android-build → Run workflow
#    ثم نزّل CatMaous-android من Artifacts.
```

## الاختبارات

منطق الرسم والحركة لا يعتمد على Kivy، لذا يُختبر مباشرة:

```bash
python3 android/tests/test_sprite_and_world.py
```

## البنية

```
main.py                     تطبيق Kivy (الرسم على canvas + اللمس + قائمة الأشكال)
catmaous_android/sprite.py  شبكة البكسلات ومولّد المستطيلات (بلا Qt/Wayland)
catmaous_android/world.py   سلوك القطة: مشي، جلوس، نوم، تربية
catmaous_android/store.py   قراءة الأشكال وحفظ الإعدادات
build_assets.py             نسخ الأشكال والأيقونة قبل البناء
buildozer.spec              إعداد الحزمة (package/version/archs)
tests/                      اختبارات بلا واجهة
```

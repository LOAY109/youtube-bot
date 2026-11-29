# سَطر (`@satr.sa0`) — استوديو النشر اليومي المزدوج (Instagram Reels + YouTube Shorts)

منظومة أتمتة كاملة تعمل عبر **GitHub Actions** يوميًا الساعة **6:00 مساءً بتوقيت السعودية** لمدة **30 يومًا**:
- تصمّم مقطعًا عموديًا (1080x1920 @ 30fps) بهوية تحريرية فخمة (بيج، أسود، أبيض، بني) وبمحرك هوك بصري قوي في أول 3 ثوانٍ (`Frame 0 Instant Impact` + `Counter Explosion` / `Card Fan` / `Redacted Secret`).
- تولّد تعليقًا صوتيًا بشريًا هادئًا وواقعيًا عبر **ElevenLabs v4** (الأساسي) مع **Fish Audio S2.1 Pro** (البديل المساند) — بدون أي صوت آلي افتراضي.
- تنشر **نفس المقطع تلقائيًا** على **إنستقرام (`@satr.sa0`)** وعلى **YouTube Shorts**، وتحدّث `history.json` لمنع التكرار.

## المفاتيح المطلوبة في GitHub Secrets

مفاتيح يوتيوب وGemini وElevenLabs محفوظة مسبقًا في هذا المستودع. أضف فقط ما ينقصك من:

| المفتاح (Secret) | الغرض |
| --- | --- |
| `COMPOSIO_API_KEY` | **(مطلوب لإنستقرام)** النشر التلقائي على `@satr.sa0` عبر اتصالك النشط في **Mcp for all** |
| `FISH_AUDIO_API_KEY` | *(اختياري — مساند)* تفعيل Fish Audio S2.1 Pro كبديل تلقائي عند نفاد رصيد ElevenLabs |

## تجربة الحلقة الأولى فورًا

من تبويب **Actions** ← اختر **Satr Daily Dual Publisher** ← اضغط **Run workflow**.

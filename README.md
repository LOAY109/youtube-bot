# نظام أتمتة قناة يوتيوب اليومي (GitHub Actions + YouTube Data API v3)

نظام سحابي متكامل ومجاني يعمل يومياً بشكل تلقائي بالكامل (100% بدون تدخل بشري) عبر [جدولة مهام GitHub Actions](https://docs.github.com/actions/using-workflows/events-that-trigger-workflows) لتأليف ومونتاج ورفع مقاطع YouTube Shorts عمودية (`1080x1920`) مباشرة إلى قناتك باستخدام [واجهة YouTube Data API v3 الرسمية لرفع الفيديوهات](https://developers.google.com/youtube/data/guides/uploading_a_video).

## مميزات النظام

* **تأليف يومي ذكي غير مكرر**: يولّد فكرة جديدة وعنواناً ووصفاً وهاشتاقات عبر Gemini API مع حفظ سجل المقاطع المنشورة في `history.json` لمنع تكرار أي فكرة.
* **تعليق صوتي عربي طبيعي**: يدعم الربط مع حسابك في Fish Audio (`s2.1-pro-free`) مع انتقال تلقائي ذكي إلى محرك الصوت المجاني `ar-SA-HamedNeural` لضمان عدم توقف البوت أبداً.
* **مونتاج برمجي عمودي (1080x1920)**: يصمم بطاقات بصرية مع دعم كامل للغة العربية (من اليمين لليسار RTL)، وشريط تقدم، وحركة كاميرا (Ken Burns Zoom) عبر FFmpeg.
* **رفع تلقائي مباشر**: يستخدم نقطة النهاية الرسمية [Videos: insert في YouTube Data API v3](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) مع تجديد تلقائي لرمز الدخول عبر [نظام توثيق OAuth 2.0 الرسمي](https://developers.google.com/youtube/data/guides/authentication).

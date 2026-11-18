#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
نظام أتمتة قناة يوتيوب بالكامل (إنتاج + تعليق صوتي + مونتاج برمجي + رفع عبر YouTube Data API v3)
المراجع الرسمية:
- رفع الفيديو عبر YouTube Data API v3: https://developers.google.com/youtube/data/guides/uploading_a_video
- مرجع نقطة النهاية videos.insert: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert
- التوثيق وتجديد رمز الدخول OAuth 2.0: https://developers.google.com/youtube/data/guides/authentication
- جدولة GitHub Actions: https://docs.github.com/actions/using-workflows/events-that-trigger-workflows
"""

import asyncio
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any

import arabic_reshaper
from bidi.algorithm import get_display
from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont
import requests

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload


ROOT_DIR = Path(__file__).resolve().parent
BUILD_DIR = ROOT_DIR / "build_output"
HISTORY_FILE = ROOT_DIR / "history.json"
CONFIG_FILE = ROOT_DIR / "config.json"

BUILD_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> Dict[str, Any]:
    """قراءة إعدادات القناة من ملف config.json."""
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    return {
        "channel_niche": "معلومات تقنية وذكاء اصطناعي سريعة ومدهشة",
        "privacy_status": "public",
        "category_id": "28",
        "made_for_kids": False,
        "voice": {
            "provider": "auto",
            "edge_tts_voice": "ar-SA-HamedNeural",
            "edge_tts_rate": "+8%"
        }
    }


def load_history() -> List[str]:
    """قراءة عناوين المقاطع السابقة لمنع تكرار الأفكار."""
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return [item.get("title", "") for item in data.get("videos", [])]
        except Exception:
            return []
    return []


def save_to_history(video_id: str, script_data: Dict[str, Any]) -> None:
    """حفظ بيانات المقطع المنشور في history.json."""
    data = {"videos": []}
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {"videos": []}

    data["videos"].append({
        "video_id": video_id,
        "title": script_data.get("title", ""),
        "topic": script_data.get("topic", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}"
    })
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def pick_gemini_model(api_key: str) -> str:
    """اختيار أحدث نموذج Gemini متاح ويدعم generateContent تلقائياً لتجنب أخطاء 404."""
    list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    resp = requests.get(list_url, timeout=30)
    resp.raise_for_status()
    models = resp.json().get("models", [])

    candidates = [
        m["name"] for m in models
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "gemini" in m.get("name", "").lower()
        and "embedding" not in m.get("name", "").lower()
        and "vision" not in m.get("name", "").lower()
        and "tts" not in m.get("name", "").lower()
        and "image" not in m.get("name", "").lower()
    ]
    # تفضيل نماذج flash الحديثة أولاً
    flash_models = [name for name in candidates if "flash" in name.lower() and "lite" not in name.lower()]
    if flash_models:
        return flash_models[-1]
    if candidates:
        return candidates[0]
    raise RuntimeError("لم يتم العثور على أي نموذج Gemini متاح يدعم توليد النصوص لهذا المفتاح.")


def generate_daily_script(config: Dict[str, Any], past_titles: List[str]) -> Dict[str, Any]:
    """
    توليد فكرة وسكربت وعنوان ووصف المقطع اليومي عبر Gemini API.
    يُخرج 4 مشاهد مترابطة مع خطاف بصري قوي في أول 3 ثوانٍ.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("المتغير السري GEMINI_API_KEY غير موجود في GitHub Secrets.")

    model_name = pick_gemini_model(api_key)
    print(f"   النموذج المختار تلقائياً: {model_name}")

    niche = config.get("channel_niche", "معلومات تقنية وذكاء اصطناعي")
    avoid_list = "، ".join(past_titles[-20:]) if past_titles else "لا توجد مقاطع سابقة"

    prompt = f"""أنت صانع محتوى يوتيوب شورتس (YouTube Shorts) محترف باللهجة السعودية البيضاء الجذابة.
مجال القناة: {niche}
المقاطع السابقة التي يجب عدم تكرارها أبداً: [{avoid_list}]

المطلوب: ابتكار موضوع جديد كلياً ومثير للفضول، وإرجاع النتيجة بصيغة JSON فقط بدون أي نص إضافي، وفق الهيكل التالي:
{{
  "topic": "اسم الموضوع باختصار",
  "title": "عنوان يوتيوب جذاب لا يتجاوز 65 حرفاً وينتهي بـ #shorts",
  "description": "وصف غني بالكلمات المفتاحية مع هاشتاقات #shorts #تقنية #ذكاء_اصطناعي",
  "tags": ["تقنية", "ذكاء اصطناعي", "معلومات", "شورتس", "السعودية"],
  "scenes": [
    {{
      "badge": "خطاف البداية",
      "headline": "عنوان قصير جداً للمشهد الأول (3-5 كلمات)",
      "subtext": "تفصيل مختصر يظهر تحت العنوان",
      "narration": "النص الصوتي للمشهد الأول بأسلوب مشوق وسريع"
    }},
    {{
      "badge": "الحقيقة الصادمة",
      "headline": "عنوان المشهد الثاني (3-5 كلمات)",
      "subtext": "تفصيل مختصر يوضح الفكرة",
      "narration": "النص الصوتي للمشهد الثاني"
    }},
    {{
      "badge": "كيف يشتغل؟",
      "headline": "عنوان المشهد الثالث (3-5 كلمات)",
      "subtext": "أرقام أو حقيقة علمية موثوقة",
      "narration": "النص الصوتي للمشهد الثالث"
    }},
    {{
      "badge": "الخلاصة",
      "headline": "سؤال تفاعلي للمشاهدين (3-5 كلمات)",
      "subtext": "اشترك في القناة لمعلومة جديدة كل يوم",
      "narration": "جملة ختامية سريعة تدعو المشاهد لكتابة رأيه في التعليقات والاشتراك"
    }}
  ]
}}"""

    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json"
        }
    }

    response = requests.post(url, json=payload, timeout=45)
    response.raise_for_status()
    result = response.json()
    raw_text = result["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(raw_text)


async def synthesize_voiceover_edge(text: str, output_mp3: Path, voice: str, rate: str) -> None:
    """توليد تعليق صوتي عربي مجاني عالي الجودة عبر Edge-TTS."""
    import edge_tts
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(output_mp3))


def synthesize_voiceover(text: str, output_mp3: Path, config: Dict[str, Any]) -> float:
    """
    توليد التعليق الصوتي للمشهد (يدعم Fish Audio API أولاً، ثم ينتقل تلقائياً إلى Edge-TTS المجاني).
    يرجع مدة الملف الصوتي بالثواني.
    """
    fish_key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
    fish_voice_id = os.environ.get("FISH_AUDIO_VOICE_ID", "").strip()
    voice_cfg = config.get("voice", {})

    used_fish = False
    if fish_key:
        try:
            headers = {
                "Authorization": f"Bearer {fish_key}",
                "Content-Type": "application/json"
            }
            body: Dict[str, Any] = {
                "text": text,
                "format": "mp3",
                "mp3_bitrate": 192
            }
            if fish_voice_id:
                body["reference_id"] = fish_voice_id

            resp = requests.post("https://api.fish.audio/v1/tts", headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1000:
                output_mp3.write_bytes(resp.content)
                used_fish = True
        except Exception as exc:
            print(f"[تنبيه] تعذر الاتصال بـ Fish Audio، سيتم استخدام المحرك الاحتياطي المجاني: {exc}")

    if not used_fish:
        edge_voice = voice_cfg.get("edge_tts_voice", "ar-SA-HamedNeural")
        edge_rate = voice_cfg.get("edge_tts_rate", "+8%")
        asyncio.run(synthesize_voiceover_edge(text, output_mp3, edge_voice, edge_rate))

    audio_info = MP3(str(output_mp3))
    return max(float(audio_info.info.length), 2.5)


def shape_arabic(text: str) -> str:
    """تشكيل الأحرف العربية وضبط اتجاه القراءة من اليمين لليسار (RTL) للرسم على الصور."""
    if not text:
        return ""
    reshaped = arabic_reshaper.reshape(text)
    return get_display(reshaped)


def load_arabic_font(size: int) -> ImageFont.FreeTypeFont:
    """البحث عن خط عربي واضح ومثبت على النظام."""
    candidates = [
        "/usr/share/fonts/truetype/hosny-amiri/Amiri-Bold.ttf",
        "/usr/share/fonts/opentype/hosny-amiri/Amiri-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def wrap_arabic_lines(text: str, max_words_per_line: int = 4) -> List[str]:
    """تقسيم النص العربي إلى أسطر متناسقة تناسب شاشة الجوال العمودية 9:16."""
    words = text.split()
    lines = []
    for i in range(0, len(words), max_words_per_line):
        chunk = " ".join(words[i:i + max_words_per_line])
        lines.append(shape_arabic(chunk))
    return lines


def render_scene_frame(
    scene: Dict[str, str],
    scene_index: int,
    total_scenes: int,
    topic_title: str,
    output_png: Path
) -> None:
    """تصميم بطاقة بصرية احترافية بدقة 1080x1920 لكل مشهد بأسلوب Dark Mode Modern Bento."""
    width, height = 1080, 1920
    palettes = [
        ((10, 15, 30), (24, 43, 89), (56, 189, 248)),
        ((15, 12, 29), (49, 27, 92), (168, 85, 247)),
        ((10, 24, 24), (19, 68, 62), (52, 211, 153)),
        ((28, 14, 18), (76, 29, 49), (251, 113, 133)),
    ]
    bg_top, bg_bottom, accent = palettes[scene_index % len(palettes)]

    img = Image.new("RGB", (width, height), bg_top)
    draw = ImageDraw.Draw(img)

    for y in range(height):
        ratio = y / height
        r = int(bg_top[0] * (1 - ratio) + bg_bottom[0] * ratio)
        g = int(bg_top[1] * (1 - ratio) + bg_bottom[1] * ratio)
        b = int(bg_top[2] * (1 - ratio) + bg_bottom[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    for x in range(0, width, 90):
        draw.line([(x, 0), (x, height)], fill=(255, 255, 255, 12), width=1)
    for y in range(0, height, 90):
        draw.line([(0, y), (width, y)], fill=(255, 255, 255, 12), width=1)

    font_badge = load_arabic_font(38)
    font_headline = load_arabic_font(74)
    font_subtext = load_arabic_font(44)
    font_narration = load_arabic_font(40)

    bar_margin = 80
    bar_y = 140
    bar_w = width - (bar_margin * 2)
    draw.rounded_rectangle(
        [bar_margin, bar_y, bar_margin + bar_w, bar_y + 14],
        radius=7,
        fill=(45, 55, 72)
    )
    progress_w = int(bar_w * ((scene_index + 1) / total_scenes))
    draw.rounded_rectangle(
        [bar_margin, bar_y, bar_margin + progress_w, bar_y + 14],
        radius=7,
        fill=accent
    )

    badge_text = shape_arabic(scene.get("badge", f"مشهد {scene_index + 1}"))
    draw.rounded_rectangle([320, 260, 760, 345], radius=42, fill=accent)
    draw.text((width // 2, 302), badge_text, font=font_badge, fill=(10, 15, 25), anchor="mm")

    card_top, card_bottom = 430, 1460
    draw.rounded_rectangle(
        [75, card_top, width - 75, card_bottom],
        radius=48,
        fill=(18, 25, 42),
        outline=accent,
        width=4
    )

    headline_lines = wrap_arabic_lines(scene.get("headline", ""), max_words_per_line=3)
    curr_y = 600
    for line in headline_lines:
        draw.text((width // 2, curr_y), line, font=font_headline, fill=(255, 255, 255), anchor="mm")
        curr_y += 105

    curr_y += 30
    draw.rounded_rectangle([280, curr_y, width - 280, curr_y + 6], radius=3, fill=accent)
    curr_y += 85

    sub_lines = wrap_arabic_lines(scene.get("subtext", ""), max_words_per_line=5)
    for line in sub_lines:
        draw.text((width // 2, curr_y), line, font=font_subtext, fill=accent, anchor="mm")
        curr_y += 72

    curr_y = 1150
    narration_lines = wrap_arabic_lines(scene.get("narration", ""), max_words_per_line=6)
    for line in narration_lines[:4]:
        draw.text((width // 2, curr_y), line, font=font_narration, fill=(215, 225, 240), anchor="mm")
        curr_y += 62

    footer_text = shape_arabic(topic_title[:45])
    draw.text((width // 2, 1620), footer_text, font=font_badge, fill=(160, 174, 192), anchor="mm")

    img.save(str(output_png), format="PNG", optimize=True)


def render_full_short_video(script_data: Dict[str, Any], config: Dict[str, Any]) -> Path:
    """تحويل المشاهد الأربعة والتعليق الصوتي إلى فيديو MP4 عمودي (1080x1920 @ 30fps)."""
    scenes = script_data.get("scenes", [])
    if not scenes:
        raise ValueError("السكربت المولد لا يحتوي على مشاهد.")

    segment_files: List[Path] = []
    topic_title = script_data.get("topic", "معلومة تقنية")

    for idx, scene in enumerate(scenes):
        png_path = BUILD_DIR / f"scene_{idx}.png"
        mp3_path = BUILD_DIR / f"scene_{idx}.mp3"
        seg_mp4 = BUILD_DIR / f"segment_{idx}.mp4"

        render_scene_frame(scene, idx, len(scenes), topic_title, png_path)
        duration = synthesize_voiceover(scene.get("narration", ""), mp3_path, config)
        clip_duration = round(duration + 0.35, 2)
        total_frames = max(int(clip_duration * 30), 60)

        if idx == 0:
            thumb_path = BUILD_DIR / "thumbnail.jpg"
            Image.open(png_path).convert("RGB").save(str(thumb_path), quality=92)

        zoom_filter = (
            f"scale=1200:-1,"
            f"zoompan=z='min(zoom+0.0008,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={total_frames}:s=1080x1920:fps=30,"
            f"format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(png_path),
            "-i", str(mp3_path),
            "-vf", zoom_filter,
            "-t", str(clip_duration),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(seg_mp4)
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        segment_files.append(seg_mp4)

    concat_txt = BUILD_DIR / "concat_list.txt"
    concat_lines = [f"file '{seg.resolve()}'" for seg in segment_files]
    concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")

    final_mp4 = BUILD_DIR / "final_short.mp4"
    concat_cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_txt),
        "-c:v", "libx264", "-preset", "fast", "-crf", "19",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(final_mp4)
    ]
    subprocess.run(concat_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return final_mp4


def get_authenticated_youtube_service():
    """إنشاء اتصال موثق مع YouTube Data API v3 باستخدام Refresh Token لتجديد الصلاحية تلقائياً."""
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

    if not (client_id and client_secret and refresh_token):
        raise RuntimeError(
            "مفاتيح يوتيوب (YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN) "
            "غير مكتملة في GitHub Secrets."
        )

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"]
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def upload_video_to_youtube(
    video_path: Path,
    script_data: Dict[str, Any],
    config: Dict[str, Any]
) -> str:
    """رفع الفيديو إلى القناة عبر نقطة النهاية الرسمية videos.insert."""
    youtube = get_authenticated_youtube_service()

    title = script_data.get("title", "معلومة تقنية جديدة #shorts")[:95]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"

    description = script_data.get("description", "") + "\n\n#shorts #يوتيوب_شورتس #تقنية"
    tags = script_data.get("tags", ["shorts", "تقنية", "ذكاء اصطناعي"])

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": str(config.get("category_id", "28")),
            "defaultLanguage": config.get("default_language", "ar"),
            "defaultAudioLanguage": config.get("default_language", "ar")
        },
        "status": {
            "privacyStatus": config.get("privacy_status", "public"),
            "selfDeclaredMadeForKids": bool(config.get("made_for_kids", False))
        }
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=4 * 1024 * 1024,
        resumable=True
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                pct = int(status.progress() * 100)
                print(f"[رفع يوتيوب] جاري الرفع... {pct}%")
        except HttpError as err:
            if err.resp.status in [500, 502, 503, 504] and retry < 5:
                retry += 1
                wait_seconds = 2 ** retry
                print(f"[إعادة محاولة] خطأ مؤقت {err.resp.status}، الانتظار {wait_seconds} ثوانٍ...")
                time.sleep(wait_seconds)
            else:
                raise

    video_id = response["id"]
    print(f"[نجاح] تم نشر المقطع بنجاح! الرابط: https://www.youtube.com/shorts/{video_id}")
    return video_id


def main() -> None:
    print("=== بدء تشغيل بوت أتمتة قناة يوتيوب اليومي ===")
    config = load_config()
    past_titles = load_history()

    print("1. توليد فكرة وسكربت غير مكرر عبر Gemini...")
    script_data = generate_daily_script(config, past_titles)
    print(f"   العنوان المولد: {script_data.get('title')}")

    print("2. توليد الصوت والمونتاج البرمجي بدقة 1080x1920...")
    final_video = render_full_short_video(script_data, config)
    print(f"   اكتمل الريندر: {final_video}")

    print("3. رفع المقطع تلقائياً إلى القناة عبر YouTube Data API v3...")
    video_id = upload_video_to_youtube(final_video, script_data, config)

    print("4. حفظ المقطع في السجل لمنع تكرار الفكرة مستقبلاً...")
    save_to_history(video_id, script_data)
    print("=== تمت المهمة اليومية بنجاح 100% ===")


if __name__ == "__main__":
    main()

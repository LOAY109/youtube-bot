#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استوديو أتمتة قناة يوتيوب الاحترافي (بحث الترندات + ElevenLabs + شخصيات وهوية ثابتة + مونتاج FFmpeg + رفع YouTube Data API v3)
"""

import asyncio
import io
import json
import os
import re
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional

import arabic_reshaper
from bidi.algorithm import get_display
from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import requests

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload


ROOT_DIR = Path(__file__).resolve().parent
BUILD_DIR = ROOT_DIR / "build_output"
ASSETS_DIR = ROOT_DIR / "assets"
HISTORY_FILE = ROOT_DIR / "history.json"
CONFIG_FILE = ROOT_DIR / "config.json"
BLUEPRINT_FILE = ROOT_DIR / "channel_blueprint.json"

BUILD_DIR.mkdir(parents=True, exist_ok=True)
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def load_json_file(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def load_config() -> Dict[str, Any]:
    return load_json_file(CONFIG_FILE, {
        "channel_niche": "معلومات تقنية وذكاء اصطناعي سريعة ومدهشة",
        "privacy_status": "public",
        "category_id": "28",
        "made_for_kids": False,
        "enable_trending_research": True,
        "enable_ai_backgrounds": True,
        "enable_ambient_music": True,
        "voice": {
            "provider": "elevenlabs_first",
            "elevenlabs_voice_id": "pNInz6obpgDQGcFmaJgB",
            "elevenlabs_model_id": "eleven_multilingual_v2",
            "edge_tts_voice": "ar-SA-HamedNeural",
            "edge_tts_rate": "+8%"
        }
    })


def load_blueprint() -> Dict[str, Any]:
    return load_json_file(BLUEPRINT_FILE, {})


def load_history() -> List[str]:
    data = load_json_file(HISTORY_FILE, {"videos": []})
    return [item.get("title", "") for item in data.get("videos", [])]


def save_to_history(video_id: str, script_data: Dict[str, Any]) -> None:
    data = load_json_file(HISTORY_FILE, {"videos": []})
    data["videos"].append({
        "video_id": video_id,
        "title": script_data.get("title", ""),
        "topic": script_data.get("topic", ""),
        "inspired_by_trend": script_data.get("trend_source", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}"
    })
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_trending_shorts_topics(niche: str) -> List[str]:
    """
    البحث عن أكثر المواضيع والترندات انتشاراً اليوم في التقنية والذكاء الاصطناعي والعلوم
    من Google News RSS العالمية والعربية لاستلهام أفكار YouTube Shorts فيروسية.
    """
    topics: List[str] = []
    rss_urls = [
        "https://news.google.com/rss/search?q=artificial+intelligence+OR+viral+tech+shorts&hl=en-US&gl=US&ceid=US:en",
        "https://news.google.com/rss/search?q=%D8%AA%D9%82%D9%86%D9%8A%D8%A9+%D8%A3%D9%88+%D8%B0%D9%83%D8%A7%D8%A1+%D8%A7%D8%B5%D8%B7%D9%86%D8%A7%D8%B9%D9%8A&hl=ar&gl=SA&ceid=SA:ar",
    ]
    for url in rss_urls:
        try:
            resp = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200:
                root = ET.fromstring(resp.text)
                for item in root.findall(".//item/title")[:8]:
                    if item.text:
                        topics.append(item.text.strip())
        except Exception:
            continue
    return topics[:12]


def get_ranked_gemini_models(api_key: str) -> List[str]:
    """ترتيب كل نماذج Gemini المتاحة (بما فيها lite و pro) لتجنب الفشل وقت الضغط."""
    list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    resp = requests.get(list_url, timeout=25)
    resp.raise_for_status()
    models = resp.json().get("models", [])

    excluded = ("embedding", "vision", "tts", "image", "aqa", "bison", "gecko", "robotics", "computer-use")
    valid = [
        m["name"] for m in models
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "gemini" in m.get("name", "").lower()
        and not any(bad in m.get("name", "").lower() for bad in excluded)
    ]

    def score_model(name: str) -> tuple:
        low = name.lower()
        is_exp = any(k in low for k in ("exp", "preview", "thinking"))
        is_20_or_15 = any(k in low for k in ("2.0-flash", "1.5-flash", "2.5-flash"))
        is_flash = "flash" in low
        return (
            0 if (is_20_or_15 and not is_exp) else (1 if (is_flash and not is_exp) else (2 if is_flash else 3)),
            1 if is_exp else 0,
            name
        )

    return sorted(valid, key=score_model)


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned)


def build_script_prompt(config: Dict[str, Any], blueprint: Dict[str, Any], past_titles: List[str], trends: List[str]) -> str:
    niche = config.get("channel_niche", "معلومات تقنية وذكاء اصطناعي")
    avoid_list = "، ".join(past_titles[-25:]) if past_titles else "لا توجد مقاطع سابقة"
    trends_text = "\n- ".join(trends) if trends else "ابحث عن أحدث وأغرب ابتكار تقني أو علمي رائج عالمياً الآن"

    return f"""أنت مخرج وكاتب محتوى YouTube Shorts محترف عالمياً، تصنع نسخاً عربية فيروسية بأسلوب القنوات التقنية الكبرى، وباللهجة السعودية البيضاء الجذابة.
مجال القناة: {niche}
مواضيع وترندات رائجة اليوم للاستلهام (اصنع منها نسخة عربية مبهرة وغير منسوخة حرفياً):
- {trends_text}

المقاطع السابقة التي يُمنع تكرارها نهائياً: [{avoid_list}]

المطلوب: إرجاع JSON نقي فقط بدون أي نص خارجي، يحتوي على 4 مشاهد متسلسلة مع وصف صورة إنجليزي دقيق (image_prompt) لكل مشهد ليتولد بالذكاء الاصطناعي بنفس الهوية الداكنة السينمائية:
{{
  "topic": "اسم الموضوع باختصار",
  "trend_source": "الفكرة أو الترند المستلهم منه",
  "title": "عنوان يوتيوب شورتس جذاب لا يتجاوز 65 حرفاً وينتهي بـ #shorts",
  "description": "وصف احترافي غني بالكلمات المفتاحية مع #shorts #تقنية #ذكاء_اصطناعي",
  "tags": ["تقنية", "ذكاء اصطناعي", "شورتس", "معلومات", "السعودية"],
  "scenes": [
    {{
      "badge": "خطاف البداية",
      "headline": "عنوان قصير صادم للمشهد الأول (3-5 كلمات)",
      "subtext": "جملة سريعة تشد الانتباه",
      "narration": "التعليق الصوتي للمشهد الأول (قصير ومشوق جداً)",
      "image_prompt": "cinematic dark futuristic tech scene, dramatic neon cyan lighting, ultra detailed 8k vertical wallpaper, no text"
    }},
    {{
      "badge": "الحقيقة الصادمة",
      "headline": "عنوان المشهد الثاني (3-5 كلمات)",
      "subtext": "تفصيل مختصر يوضح الفكرة",
      "narration": "التعليق الصوتي للمشهد الثاني",
      "image_prompt": "hyper realistic AI microchip or futuristic laboratory, dark moody purple and blue glow, vertical 9:16, no text"
    }},
    {{
      "badge": "كيف يشتغل؟",
      "headline": "عنوان المشهد الثالث (3-5 كلمات)",
      "subtext": "رقم أو حقيقة علمية مذهلة",
      "narration": "التعليق الصوتي للمشهد الثالث",
      "image_prompt": "sleek holographic data visualization floating in dark room, emerald and cyan light, photorealistic, no text"
    }},
    {{
      "badge": "الخلاصة",
      "headline": "سؤال تفاعلي للمشاهدين (3-5 كلمات)",
      "subtext": "اشترك لمعلومة جديدة كل يوم",
      "narration": "خاتمة سريعة تسأل المشاهد عن رأيه وتدعوه للاشتراك",
      "image_prompt": "futuristic glowing horizon with digital particles, dark aesthetic, high contrast, no text"
    }}
  ]
}}"""


def generate_daily_script(config: Dict[str, Any], blueprint: Dict[str, Any], past_titles: List[str]) -> Dict[str, Any]:
    """توليد السكربت مع تجربة جميع نماذج Gemini ثم الانتقال لمزود مجاني احتياطي لو تعطلت خوادم Gemini."""
    trends = fetch_trending_shorts_topics(config.get("channel_niche", "")) if config.get("enable_trending_research", True) else []
    prompt = build_script_prompt(config, blueprint, past_titles, trends)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            ranked_models = get_ranked_gemini_models(api_key)
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"}
            }
            for model_name in ranked_models[:12]:
                url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={api_key}"
                try:
                    print(f"   تجربة نموذج Gemini: {model_name}")
                    response = requests.post(url, json=payload, timeout=35)
                    if response.status_code in (404, 429, 500, 502, 503, 504):
                        print(f"   [تخطي] {model_name} أعاد {response.status_code}")
                        continue
                    response.raise_for_status()
                    raw_text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = extract_json_object(raw_text)
                    if parsed.get("scenes"):
                        print(f"   [نجاح] تم توليد السكربت عبر {model_name}")
                        return parsed
                except Exception as exc:
                    print(f"   [تخطي] {model_name}: {exc}")
                    continue
        except Exception as exc:
            print(f"   [تنبيه] تعذر الاتصال بقائمة Gemini: {exc}")

    # محرك احتياطي مجاني (Pollinations Text API) لضمان عدم توقف القناة أبداً حتى لو تعطلت خوادم Gemini
    print("   [بديل احتياطي] جاري التوليد عبر المحرك الاحتياطي المجاني...")
    for attempt in range(3):
        try:
            resp = requests.post(
                "https://text.pollinations.ai/",
                json={
                    "messages": [{"role": "user", "content": prompt}],
                    "model": "openai",
                    "jsonMode": True
                },
                timeout=45
            )
            if resp.status_code == 200 and resp.text:
                parsed = extract_json_object(resp.text)
                if parsed.get("scenes"):
                    print("   [نجاح] تم توليد السكربت عبر المحرك الاحتياطي")
                    return parsed
        except Exception as exc:
            print(f"   [إعادة محاولة البديل] {attempt + 1}: {exc}")
            time.sleep(2)

    raise RuntimeError("تعذر توليد السكربت من جميع المزودين.")


async def synthesize_voiceover_edge(text: str, output_mp3: Path, voice: str, rate: str) -> None:
    import edge_tts
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(output_mp3))


def synthesize_voiceover(text: str, output_mp3: Path, config: Dict[str, Any]) -> float:
    """
    توليد التعليق الصوتي بالترتيب التالي:
    1. ElevenLabs API (المطلوب أساسياً)
    2. Fish Audio API (اختياري)
    3. Edge-TTS السعودي المجاني (احتياطي دائم)
    """
    voice_cfg = config.get("voice", {})

    # 1. ElevenLabs
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    el_voice = os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or voice_cfg.get("elevenlabs_voice_id", "pNInz6obpgDQGcFmaJgB")
    el_model = voice_cfg.get("elevenlabs_model_id", "eleven_multilingual_v2")

    if el_key:
        try:
            el_url = f"https://api.elevenlabs.io/v1/text-to-speech/{el_voice}"
            headers = {
                "xi-api-key": el_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg"
            }
            body = {
                "text": text,
                "model_id": el_model,
                "voice_settings": {"stability": 0.45, "similarity_boost": 0.78, "style": 0.35}
            }
            resp = requests.post(el_url, headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1500:
                output_mp3.write_bytes(resp.content)
                audio_info = MP3(str(output_mp3))
                return max(float(audio_info.info.length), 2.5)
            else:
                print(f"[تنبيه ElevenLabs] استجابة {resp.status_code}: {resp.text[:150]}")
        except Exception as exc:
            print(f"[تنبيه ElevenLabs] تعذر التوليد: {exc}")

    # 2. Fish Audio
    fish_key = os.environ.get("FISH_AUDIO_API_KEY", "").strip()
    fish_voice_id = os.environ.get("FISH_AUDIO_VOICE_ID", "").strip()
    if fish_key:
        try:
            headers = {"Authorization": f"Bearer {fish_key}", "Content-Type": "application/json"}
            body = {"text": text, "format": "mp3", "mp3_bitrate": 192}
            if fish_voice_id:
                body["reference_id"] = fish_voice_id
            resp = requests.post("https://api.fish.audio/v1/tts", headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1000:
                output_mp3.write_bytes(resp.content)
                audio_info = MP3(str(output_mp3))
                return max(float(audio_info.info.length), 2.5)
        except Exception as exc:
            print(f"[تنبيه Fish Audio] {exc}")

    # 3. Edge-TTS السعودي المجاني كاحتياطي مضمون
    edge_voice = voice_cfg.get("edge_tts_voice", "ar-SA-HamedNeural")
    edge_rate = voice_cfg.get("edge_tts_rate", "+8%")
    for attempt in range(3):
        try:
            asyncio.run(synthesize_voiceover_edge(text, output_mp3, edge_voice, edge_rate))
            if output_mp3.exists() and output_mp3.stat().st_size > 500:
                audio_info = MP3(str(output_mp3))
                return max(float(audio_info.info.length), 2.5)
        except Exception as exc:
            print(f"[إعادة محاولة الصوت] {attempt + 1}: {exc}")
            time.sleep(2)

    raise RuntimeError("فشل توليد التعليق الصوتي من جميع المحركات.")


def shape_arabic(text: str) -> str:
    if not text:
        return ""
    return get_display(arabic_reshaper.reshape(text))


def load_arabic_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/hosny-amiri/Amiri-Bold.ttf",
        "/usr/share/fonts/opentype/hosny-amiri/Amiri-Bold.ttf",
        "/usr/share/fonts/truetype/hosny-amiri/Amiri-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    try:
        out = subprocess.check_output(["fc-match", "-f", "%{file}", ":lang=ar:bold"], text=True).strip()
        if out and os.path.exists(out):
            return ImageFont.truetype(out, size=size)
    except Exception:
        pass
    return ImageFont.load_default()


def wrap_arabic_lines(text: str, max_words_per_line: int = 4) -> List[str]:
    words = text.split()
    return [shape_arabic(" ".join(words[i:i + max_words_per_line])) for i in range(0, len(words), max_words_per_line)]


def fetch_ai_background(image_prompt: str, width: int = 1080, height: int = 1920) -> Optional[Image.Image]:
    """توليد خلفية سينمائية عالية الدقة للمشهد مجاناً عبر Pollinations."""
    try:
        encoded = urllib.parse.quote(image_prompt)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={int(time.time()) % 99999}"
        resp = requests.get(url, timeout=35)
        if resp.status_code == 200 and len(resp.content) > 15000:
            return Image.open(io.BytesIO(resp.content)).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    except Exception as exc:
        print(f"   [تنبيه خلفية] تعذر جلب صورة AI، سيتم استخدام الخلفية الهندسية: {exc}")
    return None


def draw_consistent_host_avatar(img: Image.Image, accent: tuple) -> None:
    """
    رسم شخصية المذيع الثابتة (راوي) في أسفل يسار الكادر بهوية موحدة في كل المقاطع
    لضمان حفظ الشخصية والتصميم الثابت للقناة.
    """
    draw = ImageDraw.Draw(img, "RGBA")
    cx, cy = 195, 1735

    # هالة مضيئة حول الشخصية
    draw.ellipse([cx - 115, cy - 115, cx + 115, cy + 115], fill=(accent[0], accent[1], accent[2], 45), outline=accent, width=4)
    draw.ellipse([cx - 102, cy - 102, cx + 102, cy + 102], fill=(16, 22, 38, 240))

    # الكتفين والملابس (ثوب/جاكيت أنيق)
    draw.chord([cx - 80, cy + 15, cx + 80, cy + 145], start=180, end=360, fill=(30, 41, 59, 255))
    draw.polygon([(cx - 18, cy + 20), (cx + 18, cy + 20), (cx, cy + 68)], fill=(accent[0], accent[1], accent[2], 255))

    # الرأس والوجه
    draw.ellipse([cx - 42, cy - 68, cx + 42, cy + 18], fill=(224, 178, 146, 255))
    # الشماغ/الشعر الأنيق
    draw.chord([cx - 46, cy - 75, cx + 46, cy - 15], start=180, end=360, fill=(15, 23, 42, 255))
    # النظارة التقنية الثابتة للشخصية
    draw.rounded_rectangle([cx - 34, cy - 38, cx - 4, cy - 18], radius=5, fill=(10, 15, 30, 220), outline=accent, width=3)
    draw.rounded_rectangle([cx + 4, cy - 38, cx + 34, cy - 18], radius=5, fill=(10, 15, 30, 220), outline=accent, width=3)
    draw.line([(cx - 4, cy - 28), (cx + 4, cy - 28)], fill=accent, width=3)


def render_scene_frame(
    scene: Dict[str, str],
    scene_index: int,
    total_scenes: int,
    topic_title: str,
    config: Dict[str, Any],
    output_png: Path
) -> None:
    width, height = 1080, 1920
    palettes = [
        ((10, 15, 30), (24, 43, 89), (56, 189, 248)),
        ((15, 12, 29), (49, 27, 92), (168, 85, 247)),
        ((10, 24, 24), (19, 68, 62), (52, 211, 153)),
        ((28, 14, 18), (76, 29, 49), (251, 113, 133)),
    ]
    bg_top, bg_bottom, accent = palettes[scene_index % len(palettes)]

    bg_img = None
    if config.get("enable_ai_backgrounds", True) and scene.get("image_prompt"):
        bg_img = fetch_ai_background(scene["image_prompt"], width, height)

    if bg_img is not None:
        img = bg_img
        overlay = Image.new("RGBA", (width, height), (8, 12, 24, 150))
        img = Image.alpha_composite(img, overlay)
    else:
        img = Image.new("RGBA", (width, height), bg_top + (255,))
        draw_bg = ImageDraw.Draw(img)
        for y in range(height):
            ratio = y / height
            r = int(bg_top[0] * (1 - ratio) + bg_bottom[0] * ratio)
            g = int(bg_top[1] * (1 - ratio) + bg_bottom[1] * ratio)
            b = int(bg_top[2] * (1 - ratio) + bg_bottom[2] * ratio)
            draw_bg.line([(0, y), (width, y)], fill=(r, g, b, 255))

    draw = ImageDraw.Draw(img, "RGBA")

    font_badge = load_arabic_font(38)
    font_headline = load_arabic_font(74)
    font_subtext = load_arabic_font(44)
    font_narration = load_arabic_font(42)

    # شريط التقدم العلوي
    bar_margin = 80
    bar_y = 130
    bar_w = width - (bar_margin * 2)
    draw.rounded_rectangle([bar_margin, bar_y, bar_margin + bar_w, bar_y + 14], radius=7, fill=(45, 55, 72, 200))
    progress_w = int(bar_w * ((scene_index + 1) / total_scenes))
    draw.rounded_rectangle([bar_margin, bar_y, bar_margin + progress_w, bar_y + 14], radius=7, fill=accent + (255,))

    # شارة المشهد
    badge_text = shape_arabic(scene.get("badge", f"مشهد {scene_index + 1}"))
    draw.rounded_rectangle([320, 240, 760, 325], radius=42, fill=accent + (245,))
    draw.text((width // 2, 282), badge_text, font=font_badge, fill=(10, 15, 25, 255), anchor="mm")

    # البطاقة الزجاجية الاحترافية شبه الشفافة
    draw.rounded_rectangle([70, 410, width - 70, 1450], radius=48, fill=(12, 18, 34, 215), outline=accent + (220,), width=4)

    headline_lines = wrap_arabic_lines(scene.get("headline", ""), max_words_per_line=3)
    curr_y = 570
    for line in headline_lines:
        draw.text((width // 2, curr_y), line, font=font_headline, fill=(255, 255, 255, 255), anchor="mm")
        curr_y += 105

    curr_y += 25
    draw.rounded_rectangle([280, curr_y, width - 280, curr_y + 6], radius=3, fill=accent + (255,))
    curr_y += 80

    sub_lines = wrap_arabic_lines(scene.get("subtext", ""), max_words_per_line=5)
    for line in sub_lines:
        draw.text((width // 2, curr_y), line, font=font_subtext, fill=accent + (255,), anchor="mm")
        curr_y += 72

    # الكابشن الواضح في أسفل البطاقة
    curr_y = 1130
    narration_lines = wrap_arabic_lines(scene.get("narration", ""), max_words_per_line=6)
    for line in narration_lines[:4]:
        draw.text((width // 2, curr_y), line, font=font_narration, fill=(235, 242, 255, 255), anchor="mm")
        curr_y += 64

    # رسم شخصية المذيع الثابتة في كل المقاطع
    draw_consistent_host_avatar(img, accent)

    # اسم الموضوع بجانب الشخصية
    footer_text = shape_arabic(topic_title[:32])
    draw.text((660, 1735), footer_text, font=font_badge, fill=(215, 225, 240, 230), anchor="mm")

    img.convert("RGB").save(str(output_png), format="PNG", optimize=True)


def run_ffmpeg(cmd: List[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"فشل FFmpeg:\n{proc.stderr[-1000:]}")


def render_full_short_video(script_data: Dict[str, Any], config: Dict[str, Any]) -> Path:
    scenes = script_data.get("scenes", [])
    if not scenes:
        raise ValueError("السكربت المولد لا يحتوي على مشاهد.")

    segment_files: List[Path] = []
    topic_title = script_data.get("topic", "معلومة تقنية")

    for idx, scene in enumerate(scenes):
        png_path = BUILD_DIR / f"scene_{idx}.png"
        mp3_path = BUILD_DIR / f"scene_{idx}.mp3"
        seg_mp4 = BUILD_DIR / f"segment_{idx}.mp4"

        render_scene_frame(scene, idx, len(scenes), topic_title, config, png_path)
        duration = synthesize_voiceover(scene.get("narration", ""), mp3_path, config)
        clip_duration = round(duration + 0.35, 2)
        total_frames = max(int(clip_duration * 30), 60)

        zoom_filter = (
            f"scale=1200:-1,"
            f"zoompan=z='min(zoom+0.0009,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={total_frames}:s=1080x1920:fps=30,"
            f"format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(png_path),
            "-i", str(mp3_path),
            "-vf", zoom_filter,
            "-t", str(clip_duration),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-shortest",
            str(seg_mp4)
        ]
        run_ffmpeg(cmd)
        segment_files.append(seg_mp4)

    concat_txt = BUILD_DIR / "concat_list.txt"
    concat_lines = [f"file '{seg.resolve()}'" for seg in segment_files]
    concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")

    raw_concat = BUILD_DIR / "raw_concat.mp4"
    run_ffmpeg([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_txt),
        "-c:v", "libx264", "-preset", "fast", "-crf", "19",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        str(raw_concat)
    ])

    final_mp4 = BUILD_DIR / "final_short.mp4"
    if config.get("enable_ambient_music", True):
        # دمج طبقة صوت خلفية هادئة جداً (Ambient Low Pad) بمستوى خافت احترافي تحت التعليق
        try:
            run_ffmpeg([
                "ffmpeg", "-y",
                "-i", str(raw_concat),
                "-f", "lavfi", "-i", "sine=frequency=110:duration=90,volume=0.025,lowpass=f=300",
                "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(final_mp4)
            ])
            return final_mp4
        except Exception as exc:
            print(f"[تنبيه] تم تخطي الخلفية الصوتية: {exc}")

    raw_concat.replace(final_mp4)
    return final_mp4


def get_authenticated_youtube_service():
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

    if not (client_id and client_secret and refresh_token):
        raise RuntimeError("مفاتيح يوتيوب غير مكتملة في GitHub Secrets.")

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


def upload_video_to_youtube(video_path: Path, script_data: Dict[str, Any], config: Dict[str, Any]) -> str:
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

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"[رفع يوتيوب] جاري الرفع... {int(status.progress() * 100)}%")
        except HttpError as err:
            if err.resp.status in [500, 502, 503, 504] and retry < 5:
                retry += 1
                time.sleep(2 ** retry)
            else:
                raise

    video_id = response["id"]
    print(f"[نجاح] تم نشر المقطع بنجاح! الرابط: https://www.youtube.com/shorts/{video_id}")
    return video_id


def main() -> None:
    print("=== بدء تشغيل استوديو أتمتة يوتيوب الاحترافي ===")
    config = load_config()
    blueprint = load_blueprint()
    past_titles = load_history()

    print("1. البحث عن الترندات وتوليد سكربت غير مكرر...")
    script_data = generate_daily_script(config, blueprint, past_titles)
    print(f"   العنوان المولد: {script_data.get('title')}")

    print("2. توليد الصوت (ElevenLabs / البديل) وتصميم المشاهد والشخصية الثابتة...")
    final_video = render_full_short_video(script_data, config)
    print(f"   اكتمل الريندر الاحترافي: {final_video}")

    print("3. رفع المقطع تلقائياً إلى القناة عبر YouTube Data API v3...")
    video_id = upload_video_to_youtube(final_video, script_data, config)

    print("4. حفظ المقطع في السجل لمنع تكرار الفكرة مستقبلاً...")
    save_to_history(video_id, script_data)
    print("=== تمت المهمة اليومية بنجاح 100% ===")


if __name__ == "__main__":
    main()

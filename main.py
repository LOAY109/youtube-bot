#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استوديو الموشن جرافيك التحريري الفاخر لأخبار الذكاء الاصطناعي (v4.0 — Claude Motion Style)
- بدون شريط علوي، بدون صندوق سكريبت سفلي، بدون مربعات صور ثابتة أو فارغة
- 4 مشاهد موشن جرافيك حقيقية بالكامل (شعار الشركة المتجهي SVG + أرقام ورسوم بيانية متحركة + بطاقات Bento + خاتمة داكنة فاخرة)
- ألوان رسمية صارمة: بيج، أسود، أبيض، بني وتدرجاتها فقط
- صوت ElevenLabs (مع طباعة تشخيص واضح لحالة المفتاح والرصيد)
"""

import json
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any

from mutagen.mp3 import MP3
from playwright.sync_api import sync_playwright
import requests

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload


ROOT_DIR = Path(__file__).resolve().parent
BUILD_DIR = ROOT_DIR / "build_output"
STUDIO_TEMPLATE = ROOT_DIR / "studio" / "template.html"
HISTORY_FILE = ROOT_DIR / "history.json"
CONFIG_FILE = ROOT_DIR / "config.json"

BUILD_DIR.mkdir(parents=True, exist_ok=True)


def load_json_file(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def load_config() -> Dict[str, Any]:
    return load_json_file(CONFIG_FILE, {
        "privacy_status": "public",
        "category_id": "28",
        "made_for_kids": False,
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "voice": {
            "elevenlabs_voice_id": "pNInz6obpgDQGcFmaJgB",
            "elevenlabs_model_id": "eleven_multilingual_v2",
            "edge_tts_voice": "ar-SA-HamedNeural",
            "edge_tts_rate": "+6%"
        }
    })


def load_history() -> List[str]:
    data = load_json_file(HISTORY_FILE, {"videos": []})
    return [item.get("title", "") for item in data.get("videos", [])]


def save_to_history(video_id: str, script_data: Dict[str, Any]) -> None:
    data = load_json_file(HISTORY_FILE, {"videos": []})
    data["videos"].append({
        "video_id": video_id,
        "title": script_data.get("title", ""),
        "brand": script_data.get("brand", ""),
        "news_source": script_data.get("news_source", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}"
    })
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_breaking_ai_news() -> List[Dict[str, str]]:
    feeds = [
        "https://news.google.com/rss/search?q=(Anthropic+OR+Claude+OR+OpenAI+OR+Gemini+OR+DeepSeek+OR+Meta+AI+OR+Nvidia)+new+model+OR+launch+when:2d&hl=en-US&gl=US&ceid=US:en",
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    ]
    articles: List[Dict[str, str]] = []
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

    for url in feeds:
        try:
            resp = requests.get(url, timeout=12, headers=headers)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[:6]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                if title:
                    articles.append({"title": title, "link": link})
        except Exception:
            continue
    return articles[:14]


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned)


def generate_motion_script(past_titles: List[str], articles: List[Dict[str, str]]) -> Dict[str, Any]:
    avoid_list = "، ".join(past_titles[-25:]) if past_titles else "لا توجد مقاطع سابقة"
    news_lines = "\n".join([f"- {a['title']}" for a in articles]) if articles else "- أحدث إطلاقات نماذج الذكاء الاصطناعي اليوم"

    prompt = f"""أنت مخرج موشن جرافيك ومحلل ذكاء اصطناعي محترف (بأسلوب مقاطع Claude / Anthropic التحريرية الفاخرة) تصنع YouTube Shorts باللهجة السعودية البيضاء الراقية.
اختر أقوى وأحدث خبر تقني/إطلاق نموذج ذكاء اصطناعي من القائمة التالية (غير مكرر):
{news_lines}

المقاطع السابقة الممنوع تكرارها: [{avoid_list}]

أرجع JSON نقي فقط وفق الهيكل التالي بالضبط (لاحظ أن كل مشهد له نوع تصميم موشن جرافيك مختلف بالكامل: hero_brand ثم data_metric ثم bento_stack ثم kinetic_finale):
{{
  "brand": "اسم الشركة بالإنجليزية من بين: claude أو openai أو google أو microsoft أو meta أو ai",
  "news_source": "الخبر الذي استند إليه المقطع",
  "title": "عنوان يوتيوب شورتس ذكي وجذاب لا يتجاوز 62 حرفاً وينتهي بـ #shorts",
  "description": "وصف تحليلي غني بالكلمات المفتاحية مع #shorts #ذكاء_اصطناعي #تقنية",
  "tags": ["ذكاء اصطناعي", "تقنية", "شورتس", "AI", "تحليل"],
  "scenes": [
    {{
      "scene_type": "hero_brand",
      "badge": "تحديث الذكاء الاصطناعي",
      "headline": "عنوان خطاف قوي (3-4 كلمات)",
      "subtext": "جملة سريعة تلخص جوهر الإطلاق",
      "narration": "التعليق الصوتي الافتتاحي باللهجة السعودية البيضاء الراقية (14-18 كلمة)"
    }},
    {{
      "scene_type": "data_metric",
      "badge": "الأرقام تتحدث",
      "headline": "قفزة في الأداء",
      "metric_value": "رقم أو نسبة بارزة مثل 3x أو 94% أو $10B",
      "metric_label": "توضيح مختصر للرقم في سطر واحد",
      "chart_bars": [
        {{"label": "النموذج الجديد", "value": 92, "display": "92%"}},
        {{"label": "الجيل السابق", "value": 64, "display": "64%"}},
        {{"label": "متوسط السوق", "value": 48, "display": "48%"}}
      ],
      "narration": "التعليق الصوتي للمشهد الثاني يشرح الرقم والفارق الحقيقي (16-20 كلمة)"
    }},
    {{
      "scene_type": "bento_stack",
      "badge": "أبرز 3 تحولات",
      "headline": "وش اللي تغيّر فعلياً؟",
      "bento_items": [
        {{"title": "ميزة أولى (3 كلمات)", "desc": "شرح مختصر جداً في 5 كلمات"}},
        {{"title": "ميزة ثانية (3 كلمات)", "desc": "شرح مختصر جداً في 5 كلمات"}},
        {{"title": "ميزة ثالثة (3 كلمات)", "desc": "شرح مختصر جداً في 5 كلمات"}}
      ],
      "narration": "التعليق الصوتي للمشهد الثالث يستعرض أبرز التحولات بسلاسة (16-22 كلمة)"
    }},
    {{
      "scene_type": "kinetic_finale",
      "headline": "سؤال أو خلاصة ذكية (3-4 كلمات)",
      "highlight_phrase": "عبارة ختامية قصيرة (3 كلمات)",
      "subtext": "شاركنا رأيك في التعليقات",
      "narration": "خاتمة رصينة وسريعة تدعو المشاهد للنقاش والاشتراك (12-16 كلمة)"
    }}
  ]
}}"""

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            list_resp = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}", timeout=20)
            if list_resp.status_code == 200:
                models = [
                    m["name"] for m in list_resp.json().get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])
                    and "gemini" in m.get("name", "").lower()
                    and not any(b in m.get("name", "").lower() for b in ("image", "tts", "embedding", "vision", "robotics"))
                ]
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"}
                }
                for model_name in models[:8]:
                    try:
                        resp = requests.post(
                            f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={api_key}",
                            json=payload,
                            timeout=30
                        )
                        if resp.status_code == 200:
                            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                            parsed = extract_json_object(raw)
                            if parsed.get("scenes"):
                                print(f"   [Gemini] تم توليد سكربت الموشن جرافيك عبر {model_name}")
                                return parsed
                    except Exception:
                        continue
        except Exception:
            pass

    for attempt in range(3):
        try:
            resp = requests.post(
                "https://text.pollinations.ai/",
                json={"messages": [{"role": "user", "content": prompt}], "model": "openai", "jsonMode": True},
                timeout=45
            )
            if resp.status_code == 200 and resp.text:
                parsed = extract_json_object(resp.text)
                if parsed.get("scenes"):
                    return parsed
        except Exception:
            time.sleep(2)

    raise RuntimeError("تعذر توليد السكربت اليومي.")


def synthesize_voiceover(text: str, output_mp3: Path, config: Dict[str, Any]) -> float:
    voice_cfg = config.get("voice", {})
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or voice_cfg.get("elevenlabs_voice_id", "pNInz6obpgDQGcFmaJgB")
    model_id = voice_cfg.get("elevenlabs_model_id", "eleven_multilingual_v2")

    if el_key and el_key.startswith("sk_"):
        key_hint = f"...{el_key[-4:]}"
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
            headers = {"xi-api-key": el_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}
            body = {
                "text": text,
                "model_id": model_id,
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.78, "style": 0.25, "use_speaker_boost": True}
            }
            resp = requests.post(url, headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1500:
                output_mp3.write_bytes(resp.content)
                print(f"   [ElevenLabs ✅] تم توليد الصوت بنجاح بالمفتاح {key_hint}")
                return max(float(MP3(str(output_mp3)).info.length), 2.5)
            else:
                print(f"   [تنبيه ElevenLabs للمفتاح {key_hint}] {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            print(f"   [تنبيه ElevenLabs] {exc}")

    edge_voice = voice_cfg.get("edge_tts_voice", "ar-SA-HamedNeural")
    edge_rate = voice_cfg.get("edge_tts_rate", "+6%")
    for attempt in range(3):
        try:
            subprocess.run(
                ["edge-tts", "--voice", edge_voice, "--rate", edge_rate, "--text", text, "--write-media", str(output_mp3)],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            if output_mp3.exists() and output_mp3.stat().st_size > 500:
                return max(float(MP3(str(output_mp3)).info.length), 2.5)
        except Exception:
            time.sleep(2)

    raise RuntimeError("فشل توليد التعليق الصوتي.")


def run_ffmpeg(cmd: List[str]) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("برنامج ffmpeg غير مثبت.")
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"فشل FFmpeg:\n{proc.stderr[-1200:]}")


def render_claude_style_video(script_data: Dict[str, Any], config: Dict[str, Any]) -> Path:
    scenes = script_data.get("scenes", [])
    fps = int(config.get("fps", 30))
    width = int(config.get("width", 1080))
    height = int(config.get("height", 1920))
    brand = script_data.get("brand", "ai")

    prepared = []
    for idx, scene in enumerate(scenes):
        print(f"   [تجهيز مشهد {idx + 1}/{len(scenes)}] ({scene.get('scene_type')}) توليد الصوت...")
        mp3_path = BUILD_DIR / f"scene_{idx}.mp3"
        duration = synthesize_voiceover(scene.get("narration", ""), mp3_path, config)
        clip_duration = round(duration + 0.35, 2)
        payload = dict(scene)
        payload["brand"] = brand
        payload["duration"] = clip_duration
        prepared.append({
            "idx": idx,
            "mp3_path": mp3_path,
            "clip_duration": clip_duration,
            "total_frames": max(int(clip_duration * fps), fps * 2),
            "payload": payload
        })

    segment_files: List[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(STUDIO_TEMPLATE.resolve().as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")

        for item in prepared:
            idx = item["idx"]
            print(f"   [ريندر موشن جرافيك {idx + 1}/{len(prepared)}] تصوير {item['total_frames']} إطار...")
            page.evaluate("window.setupScene", item["payload"])
            page.wait_for_timeout(120)

            frames_dir = BUILD_DIR / f"frames_{idx}"
            frames_dir.mkdir(parents=True, exist_ok=True)
            for f_num in range(item["total_frames"]):
                page.evaluate("window.renderAt", f_num / fps)
                page.screenshot(path=str(frames_dir / f"f_{f_num:04d}.jpg"), type="jpeg", quality=92)

            seg_mp4 = BUILD_DIR / f"segment_{idx}.mp4"
            run_ffmpeg([
                "ffmpeg", "-y",
                "-framerate", str(fps),
                "-i", str(frames_dir / "f_%04d.jpg"),
                "-i", str(item["mp3_path"]),
                "-t", str(item["clip_duration"]),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest",
                str(seg_mp4)
            ])
            segment_files.append(seg_mp4)

        browser.close()

    concat_txt = BUILD_DIR / "concat_list.txt"
    concat_txt.write_text("\n".join([f"file '{seg.resolve()}'" for seg in segment_files]), encoding="utf-8")

    final_mp4 = BUILD_DIR / "final_claude_motion_short.mp4"
    run_ffmpeg([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_txt),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        str(final_mp4)
    ])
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
    title = script_data.get("title", "أحدث تطورات الذكاء الاصطناعي #shorts")[:95]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"

    body = {
        "snippet": {
            "title": title,
            "description": script_data.get("description", "") + "\n\n#shorts #ذكاء_اصطناعي #تقنية",
            "tags": script_data.get("tags", ["shorts", "ذكاء اصطناعي", "تقنية"]),
            "categoryId": str(config.get("category_id", "28")),
            "defaultLanguage": "ar",
            "defaultAudioLanguage": "ar"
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
    print(f"[نجاح] تم نشر مقطع الموشن جرافيك بنجاح! الرابط: https://www.youtube.com/shorts/{video_id}")
    return video_id


def main() -> None:
    print("=== بدء تشغيل استوديو الموشن جرافيك v4.0 (Claude Style) ===")
    config = load_config()
    past_titles = load_history()

    print("1. رصد أحدث إطلاقات الذكاء الاصطناعي اليوم...")
    articles = fetch_breaking_ai_news()
    print(f"   تم رصد {len(articles)} خبر/إطلاق حديث.")

    print("2. تأليف سيناريو الموشن جرافيك المتنوع...")
    script_data = generate_motion_script(past_titles, articles)
    print(f"   العنوان: {script_data.get('title')} | الشركة: {script_data.get('brand')}")

    print("3. ريندر الموشن جرافيك الكامل (شعارات SVG + رسوم بيانية + بطاقات Bento)...")
    final_video = render_claude_style_video(script_data, config)

    print("4. الرفع المباشر إلى يوتيوب...")
    video_id = upload_video_to_youtube(final_video, script_data, config)

    print("5. حفظ المقطع في history.json...")
    save_to_history(video_id, script_data)
    print("=== تمت المهمة بنجاح 100% ===")


if __name__ == "__main__":
    main()

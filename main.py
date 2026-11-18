#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استوديو أتمتة قناة أخبار الذكاء الاصطناعي الاحترافي (v2.2)
- رصد مباشر لأحدث إطلاقات وتحديثات الذكاء الاصطناعي اليومية
- جلب صور حقيقية من أخبار الإطلاق + توليد صور عبر Nano Banana (Gemini Image)
- تعليق صوتي عبر ElevenLabs أولاً، مع انتقال تلقائي ذكي إلى ar-SA-HamedNeural عبر CLI (بدون أي تعارض مع Playwright)
- مونتاج موشن جرافيك حقيقي 30fps بدقة 1080x1920 عبر Chromium HTML5/CSS3/SVG (عربي RTL أصلي 100%)
- رفع تلقائي عبر YouTube Data API v3
"""

import base64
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

from bs4 import BeautifulSoup
from mutagen.mp3 import MP3
from PIL import Image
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
        "channel_niche": "أحدث تطورات وإطلاقات نماذج الذكاء الاصطناعي اليومية",
        "privacy_status": "public",
        "category_id": "28",
        "made_for_kids": False,
        "default_language": "ar",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "voice": {
            "elevenlabs_voice_id": "pNInz6obpgDQGcFmaJgB",
            "elevenlabs_model_id": "eleven_multilingual_v2",
            "edge_tts_voice": "ar-SA-HamedNeural",
            "edge_tts_rate": "+8%"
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
        "topic": script_data.get("topic", ""),
        "news_source": script_data.get("news_source", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}"
    })
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_breaking_ai_news() -> List[Dict[str, str]]:
    feeds = [
        "https://news.google.com/rss/search?q=(OpenAI+OR+Gemini+OR+Claude+OR+DeepSeek+OR+Anthropic+OR+Meta+AI+OR+Grok)+new+model+OR+update+when:2d&hl=en-US&gl=US&ceid=US:en",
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


def extract_og_image_from_url(url: str) -> Optional[bytes]:
    if not url or "news.google.com" in url:
        return None
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        resp = requests.get(url, timeout=10, headers=headers, allow_redirects=True)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "html.parser")
        meta = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "twitter:image"})
        if not meta or not meta.get("content"):
            return None
        img_url = meta["content"].strip()
        if not img_url.startswith("http"):
            return None
        img_resp = requests.get(img_url, timeout=12, headers=headers)
        if img_resp.status_code == 200 and len(img_resp.content) > 25000:
            im = Image.open(io.BytesIO(img_resp.content))
            if im.width >= 600 and im.height >= 400:
                return img_resp.content
    except Exception:
        pass
    return None


def generate_image_nano_banana(prompt: str, config: Dict[str, Any]) -> Optional[bytes]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    models = config.get("visuals", {}).get(
        "nano_banana_models",
        ["gemini-nano-banana-2.1", "gemini-3.1-flash-image", "gemini-2.5-flash-image"]
    )
    payload = {
        "contents": [{"parts": [{"text": f"Create a dramatic, ultra-clean editorial tech visual (no text, no watermarks): {prompt}"}]}],
        "generationConfig": {"responseModalities": ["IMAGE"]}
    }
    for model in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = requests.post(url, json=payload, timeout=35)
            if resp.status_code != 200:
                continue
            parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    print(f"   [Nano Banana] تم توليد صورة المشهد عبر {model}")
                    return base64.b64decode(inline["data"])
        except Exception:
            continue
    return None


def generate_image_fallback(prompt: str) -> Optional[bytes]:
    try:
        encoded = urllib.parse.quote(f"{prompt}, cinematic dark tech lighting, ultra sharp 8k, no text, no watermark")
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1080&nologo=true&seed={int(time.time() * 100) % 99999}"
        resp = requests.get(url, timeout=35)
        if resp.status_code == 200 and len(resp.content) > 15000:
            return resp.content
    except Exception:
        pass
    return None


def prepare_scene_image_data_uri(scene: Dict[str, Any], news_images: List[bytes], scene_idx: int, config: Dict[str, Any]) -> str:
    img_bytes: Optional[bytes] = None
    if scene_idx == 0 and news_images:
        img_bytes = news_images[0]
        print("   [صورة حقيقية] استخدام الصورة الرسمية للخبر في المشهد الأول")
    elif scene_idx == 1 and len(news_images) > 1:
        img_bytes = news_images[1]
        print("   [صورة حقيقية] استخدام صورة حقيقية ثانية في المشهد الثاني")

    if img_bytes is None and config.get("visuals", {}).get("use_nano_banana_generation", True):
        img_bytes = generate_image_nano_banana(scene.get("image_prompt", "futuristic AI technology"), config)

    if img_bytes is None:
        img_bytes = generate_image_fallback(scene.get("image_prompt", "futuristic AI technology"))

    if img_bytes is not None:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=90)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"

    im = Image.new("RGB", (1080, 1080), (14, 23, 42))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned)


def generate_breaking_ai_script(config: Dict[str, Any], past_titles: List[str], articles: List[Dict[str, str]]) -> Dict[str, Any]:
    avoid_list = "، ".join(past_titles[-25:]) if past_titles else "لا توجد مقاطع سابقة"
    news_lines = "\n".join([f"- {a['title']}" for a in articles]) if articles else "- أحدث إطلاقات نماذج الذكاء الاصطناعي اليوم"

    prompt = f"""أنت مخرج وصانع محتوى يوتيوب شورتس (YouTube Shorts) عربي محترف متخصص في التغطية العاجلة لأحدث إطلاقات وتطورات الذكاء الاصطناعي.
أحدث أخبار الذكاء الاصطناعي اليوم (اختر أهم وأقوى خبر/إطلاق جديد واصنع عنه مقطعاً عربياً احترافياً باللهجة السعودية البيضاء الجذابة):
{news_lines}

المقاطع السابقة التي يُمنع تكرارها نهائياً: [{avoid_list}]

أرجع JSON نقي فقط بدون أي نص خارجه وفق الهيكل التالي:
{{
  "topic": "عنوان الموضوع المختصر (كلمتان إلى 3 كلمات)",
  "news_source": "الخبر الذي استند إليه المقطع",
  "title": "عنوان يوتيوب شورتس عربي جذاب وقوي لا يتجاوز 62 حرفاً وينتهي بـ #shorts",
  "description": "وصف غني بالمعلومات مع هاشتاقات #shorts #ذكاء_اصطناعي #تقنية",
  "tags": ["ذكاء اصطناعي", "AI", "تقنية", "شورتس", "أخبار التقنية"],
  "scenes": [
    {{
      "badge": "عاجل اليوم",
      "headline": "عنوان خطاف صادم (3-4 كلمات)",
      "subtext": "جملة سريعة تلخص الصدمة",
      "source_label": "أحدث إطلاقات AI",
      "narration": "التعليق الصوتي للمشهد الأول بأسلوب سريع وجذاب (12-16 كلمة)",
      "image_prompt": "cinematic editorial shot of futuristic AI neural processor glowing neon cyan in dark studio, hyper realistic"
    }},
    {{
      "badge": "وش الجديد؟",
      "headline": "أهم ميزة في التحديث (3-4 كلمات)",
      "subtext": "تفصيل دقيق ومثير للاهتمام",
      "source_label": "مقارنة الأداء",
      "narration": "التعليق الصوتي للمشهد الثاني يشرح الميزة الخارقة (15-20 كلمة)",
      "image_prompt": "sleek futuristic holographic AI interface with glowing data streams on dark obsidian desk, 8k photorealistic"
    }},
    {{
      "badge": "التأثير الحقيقي",
      "headline": "كيف بيغير شغلنا؟ (3-4 كلمات)",
      "subtext": "نتيجة عملية تهم المشاهد",
      "source_label": "مستقبل التقنية",
      "narration": "التعليق الصوتي للمشهد الثالث يوضح كيف يستفيد المشاهد منه (15-20 كلمة)",
      "image_prompt": "modern tech creator workspace with glowing AI holographic assistant floating above screen, moody purple cyan lighting"
    }},
    {{
      "badge": "رأيك يهمنا",
      "headline": "هل بتجربه اليوم؟",
      "subtext": "اشترك لتصلك أخبار الذكاء الاصطناعي أولاً بأول",
      "source_label": "تابع الجديد يومياً",
      "narration": "خاتمة سريعة تسأل المشاهد عن رأيه في التعليقات وتدعوه للاشتراك (12-15 كلمة)",
      "image_prompt": "abstract glowing horizon of artificial intelligence light waves in deep space dark theme, high contrast"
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
                    "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}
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
                                print(f"   [Gemini] تم توليد السكربت عبر {model_name}")
                                return parsed
                    except Exception:
                        continue
        except Exception:
            pass

    print("   [بديل النصوص] التوليد عبر المحرك الاحتياطي السريع...")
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


def synthesize_voiceover_smart(text: str, output_mp3: Path, config: Dict[str, Any]) -> float:
    """
    الأولوية الأولى: ElevenLabs (eleven_multilingual_v2).
    البديل التلقائي: edge-tts CLI (ar-SA-HamedNeural) في عملية مستقلة بدون أي تعارض مع event loop.
    """
    voice_cfg = config.get("voice", {})
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or voice_cfg.get("elevenlabs_voice_id", "pNInz6obpgDQGcFmaJgB")
    model_id = voice_cfg.get("elevenlabs_model_id", "eleven_multilingual_v2")

    if el_key and el_key.startswith("sk_"):
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
            headers = {"xi-api-key": el_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}
            body = {
                "text": text,
                "model_id": model_id,
                "voice_settings": {
                    "stability": voice_cfg.get("stability", 0.45),
                    "similarity_boost": voice_cfg.get("similarity_boost", 0.78),
                    "style": voice_cfg.get("style", 0.35),
                    "use_speaker_boost": True
                }
            }
            resp = requests.post(url, headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1500:
                output_mp3.write_bytes(resp.content)
                return max(float(MP3(str(output_mp3)).info.length), 2.5)
            else:
                print(f"   [تنبيه ElevenLabs] استجابة {resp.status_code}، سيتم استخدام الصوت السعودي الاحتياطي...")
        except Exception as exc:
            print(f"   [تنبيه ElevenLabs] تعذر الاتصال: {exc}")

    edge_voice = voice_cfg.get("edge_tts_voice", "ar-SA-HamedNeural")
    edge_rate = voice_cfg.get("edge_tts_rate", "+8%")
    for attempt in range(3):
        try:
            cmd = [
                "edge-tts",
                "--voice", edge_voice,
                "--rate", edge_rate,
                "--text", text,
                "--write-media", str(output_mp3)
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if output_mp3.exists() and output_mp3.stat().st_size > 500:
                return max(float(MP3(str(output_mp3)).info.length), 2.5)
        except Exception as exc:
            print(f"   [إعادة محاولة الصوت] {attempt + 1}: {exc}")
            time.sleep(2)

    raise RuntimeError("فشل توليد التعليق الصوتي من جميع المحركات.")


def run_ffmpeg(cmd: List[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"فشل FFmpeg:\n{proc.stderr[-1200:]}")


def render_pro_motion_video(script_data: Dict[str, Any], articles: List[Dict[str, str]], config: Dict[str, Any]) -> Path:
    scenes = script_data.get("scenes", [])
    fps = int(config.get("fps", 30))
    width = int(config.get("width", 1080))
    height = int(config.get("height", 1920))

    # 1. جلب الصور الحقيقية أولاً
    news_images: List[bytes] = []
    if config.get("visuals", {}).get("use_real_news_images", True):
        for art in articles[:6]:
            img_b = extract_og_image_from_url(art.get("link", ""))
            if img_b:
                news_images.append(img_b)
            if len(news_images) >= 2:
                break

    # 2. تجهيز الصوت والصور لجميع المشاهد قبل فتح متصفح Playwright
    prepared_scenes: List[Dict[str, Any]] = []
    topic_short = script_data.get("topic", "نبض AI")[:26]
    for idx, scene in enumerate(scenes):
        print(f"   [تجهيز مشهد {idx + 1}/{len(scenes)}] الصوت + الصور...")
        mp3_path = BUILD_DIR / f"scene_{idx}.mp3"
        duration = synthesize_voiceover_smart(scene.get("narration", ""), mp3_path, config)
        clip_duration = round(duration + 0.3, 2)
        img_uri = prepare_scene_image_data_uri(scene, news_images, idx, config)
        prepared_scenes.append({
            "idx": idx,
            "mp3_path": mp3_path,
            "clip_duration": clip_duration,
            "total_frames": max(int(clip_duration * fps), fps * 2),
            "payload": {
                "scene_index": idx,
                "total_scenes": len(scenes),
                "duration": clip_duration,
                "topic_short": topic_short,
                "badge": scene.get("badge", f"مشهد {idx + 1}"),
                "headline": scene.get("headline", ""),
                "subtext": scene.get("subtext", ""),
                "source_label": scene.get("source_label", "تغطية AI"),
                "narration": scene.get("narration", ""),
                "image_data_uri": img_uri
            }
        })

    # 3. ريندر الإطارات بدقة 1080x1920 @ 30fps عبر Chromium Playwright
    segment_files: List[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(STUDIO_TEMPLATE.resolve().as_uri(), wait_until="networkidle")

        for item in prepared_scenes:
            idx = item["idx"]
            print(f"   [ريندر مشهد {idx + 1}/{len(prepared_scenes)}] تصوير {item['total_frames']} إطار بدقة 1080x1920...")
            page.evaluate("window.setupScene", item["payload"])
            page.wait_for_timeout(150)

            frames_dir = BUILD_DIR / f"frames_{idx}"
            frames_dir.mkdir(parents=True, exist_ok=True)
            for f_num in range(item["total_frames"]):
                t = f_num / fps
                page.evaluate("window.renderAt", t)
                page.screenshot(path=str(frames_dir / f"f_{f_num:04d}.jpg"), type="jpeg", quality=90)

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

    raw_mp4 = BUILD_DIR / "raw_merged.mp4"
    run_ffmpeg([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_txt),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        str(raw_mp4)
    ])

    final_mp4 = BUILD_DIR / "final_pro_short.mp4"
    try:
        run_ffmpeg([
            "ffmpeg", "-y",
            "-i", str(raw_mp4),
            "-f", "lavfi", "-i", "sine=frequency=98:duration=90,volume=0.02,lowpass=f=260",
            "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(final_mp4)
        ])
        return final_mp4
    except Exception:
        raw_mp4.replace(final_mp4)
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
    print(f"[نجاح] تم نشر المقطع الاحترافي بنجاح! الرابط: https://www.youtube.com/shorts/{video_id}")
    return video_id


def main() -> None:
    print("=== بدء تشغيل استوديو الذكاء الاصطناعي الاحترافي v2.2 ===")
    config = load_config()
    past_titles = load_history()

    print("1. رصد أحدث إطلاقات وأخبار الذكاء الاصطناعي اليوم...")
    articles = fetch_breaking_ai_news()
    print(f"   تم رصد {len(articles)} خبر/إطلاق حديث.")

    print("2. كتابة السكربت العربي الفيروسي...")
    script_data = generate_breaking_ai_script(config, past_titles, articles)
    print(f"   العنوان: {script_data.get('title')}")

    print("3. الريندر الاحترافي (HTML5 30fps + صوت ElevenLabs/البديل + صور حقيقية و Nano Banana)...")
    final_video = render_pro_motion_video(script_data, articles, config)

    print("4. الرفع المباشر إلى يوتيوب عبر YouTube Data API v3...")
    video_id = upload_video_to_youtube(final_video, script_data, config)

    print("5. حفظ المقطع في السجل لمنع التكرار...")
    save_to_history(video_id, script_data)
    print("=== تمت المهمة بنجاح 100% ===")


if __name__ == "__main__":
    main()

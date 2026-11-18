#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استوديو أتمتة قناة أخبار الذكاء الاصطناعي التحريري الفاخر (v3.0)
- هوية بصرية رسمية صارمة: بيج، أسود، أبيض، بني وتدرجاتها فقط (بدون بنفسجي أو نيون)
- محتوى تحليلي عميق لأحدث إطلاقات الذكاء الاصطناعي اليومية بدون عناوين مبتذلة
- صور حقيقية من المقالات + توليد صور تحريرية دافئة عبر Nano Banana
- تعليق صوتي عبر ElevenLabs أولاً (وعند نفاد الرصيد ينتقل تلقائياً للبديل حتى لا تتوقف القناة)
"""

import base64
import io
import json
import os
import re
import shutil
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
        "channel_niche": "أحدث تطورات وإطلاقات نماذج الذكاء الاصطناعي اليومية بأسلوب تحليلي رصين",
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
        "topic": script_data.get("topic", ""),
        "news_source": script_data.get("news_source", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "youtube_url": f"https://www.youtube.com/shorts/{video_id}"
    })
    HISTORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_breaking_ai_news() -> List[Dict[str, str]]:
    feeds = [
        "https://news.google.com/rss/search?q=(OpenAI+OR+Gemini+OR+Claude+OR+DeepSeek+OR+Anthropic+OR+Meta+AI+OR+Nvidia)+model+OR+launch+when:2d&hl=en-US&gl=US&ceid=US:en",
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
    style_guard = (
        "Minimalist luxury editorial photography, warm beige, espresso brown, crisp white, and deep matte black palette ONLY. "
        "Strictly NO purple, NO violet, NO neon cyan, NO cyberpunk glow, NO text, NO watermarks. "
    )
    payload = {
        "contents": [{"parts": [{"text": f"{style_guard}{prompt}"}]}],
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
                    print(f"   [Nano Banana] تم توليد صورة تحريرية عبر {model}")
                    return base64.b64decode(inline["data"])
        except Exception:
            continue
    return None


def generate_image_fallback(prompt: str) -> Optional[bytes]:
    try:
        styled = (
            f"{prompt}, minimalist luxury architectural editorial photography, "
            "warm beige sand espresso brown matte black and white palette, natural studio lighting, "
            "no purple, no neon, no text, no watermark"
        )
        encoded = urllib.parse.quote(styled)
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

    if img_bytes is None and config.get("visuals", {}).get("use_nano_banana_generation", True):
        img_bytes = generate_image_nano_banana(scene.get("image_prompt", "minimalist technology desk"), config)

    if img_bytes is None:
        img_bytes = generate_image_fallback(scene.get("image_prompt", "minimalist technology desk"))

    if img_bytes is not None:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"

    im = Image.new("RGB", (1080, 1080), (43, 37, 32))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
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

    prompt = f"""أنت محرر تقني رفيع المستوى (بأسلوب منصة ثمانية و The Economist) تكتب تقارير YouTube Shorts ذكية، عميقة، ورصينة باللهجة السعودية البيضاء الراقية عن أحدث إطلاقات وتطورات الذكاء الاصطناعي اليوم.
تجنب تماماً العناوين المبتذلة أو المبالغات الفارغة؛ ركّز على القصة الحقيقية، الرقم الدقيق، والسبب الذي يجعل هذا التطور مهماً فعلاً.

أحدث أخبار الذكاء الاصطناعي اليوم (اختر أقوى خبر حقيقي ومثير للاهتمام):
{news_lines}

المقاطع السابقة التي يُمنع تكرارها نهائياً: [{avoid_list}]

أرجع JSON نقي فقط بدون أي نص خارجه وفق الهيكل التالي (واجعل أوصاف الصور image_prompt بأسلوب تصوير تحريري فاخر بألوان البيج والأسود والأبيض والبني فقط، بدون نيون أو بنفسجي):
{{
  "topic": "عنوان مختصر جداً للترويسة (2-3 كلمات)",
  "news_source": "الخبر الذي استند إليه التقرير",
  "title": "عنوان ذكي ورصين وجذاب لا يتجاوز 62 حرفاً وينتهي بـ #shorts",
  "description": "ملخص تحليلي دقيق مع هاشتاقات #shorts #ذكاء_اصطناعي #تقنية",
  "tags": ["ذكاء اصطناعي", "تقنية", "تحليل", "AI", "شورتس"],
  "scenes": [
    {{
      "badge": "الحدث اليوم",
      "headline": "عنوان تحريري قوي (3-4 كلمات)",
      "subtext": "جملة دقيقة تلخص جوهر الخبر",
      "source_label": "رصد تقني",
      "narration": "افتتاحية ذكية ومباشرة تضع المشاهد في قلب الحدث فوراً (14-18 كلمة)",
      "image_prompt": "minimalist architectural photograph of a sleek matte black silicon chip on warm travertine beige stone, soft natural shadows"
    }},
    {{
      "badge": "ما الذي تغيّر؟",
      "headline": "الفارق الحقيقي في التحديث",
      "subtext": "تفصيل تقني أو رقم واضح",
      "source_label": "قراءة في الأرقام",
      "narration": "شرح ذكي وسلس لما يميز هذا الإطلاق عن المنافسين (16-22 كلمة)",
      "image_prompt": "luxury editorial minimalist office desk in warm oak wood, matte black laptop, cream paper notebook, warm sunlight"
    }},
    {{
      "badge": "الأثر العملي",
      "headline": "كيف ينعكس على عملك؟",
      "subtext": "فائدة ملموسة للمستخدمين والشركات",
      "source_label": "التحول الرقمي",
      "narration": "توضيح عملي كيف يغير هذا التطور طريقة عملنا أو حياتنا اليومية (16-22 كلمة)",
      "image_prompt": "minimalist modern museum-like workspace with warm beige concrete walls, espresso brown leather chair, soft warm lighting"
    }},
    {{
      "badge": "الخلاصة",
      "headline": "هل نعيش نقطة تحول؟",
      "subtext": "شاركنا قراءتك في التعليقات وتابع التحديثات اليومية",
      "source_label": "تقرير يومي",
      "narration": "خاتمة رصينة تطرح سؤالاً ذكياً للنقاش في التعليقات وتدعو للمتابعة (13-16 كلمة)",
      "image_prompt": "minimalist warm desert horizon at golden hour in soft beige and deep brown tones, clean editorial composition"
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
                                print(f"   [Gemini] تم توليد التقرير عبر {model_name}")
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

    raise RuntimeError("تعذر توليد التقرير اليومي.")


def synthesize_voiceover_smart(text: str, output_mp3: Path, config: Dict[str, Any]) -> float:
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
                    "stability": voice_cfg.get("stability", 0.5),
                    "similarity_boost": voice_cfg.get("similarity_boost", 0.78),
                    "style": voice_cfg.get("style", 0.25),
                    "use_speaker_boost": True
                }
            }
            resp = requests.post(url, headers=headers, json=body, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 1500:
                output_mp3.write_bytes(resp.content)
                return max(float(MP3(str(output_mp3)).info.length), 2.5)
            else:
                print(f"   [تنبيه ElevenLabs] استجابة {resp.status_code} ({resp.text[:140]})، تم التحويل للصوت الاحتياطي...")
        except Exception as exc:
            print(f"   [تنبيه ElevenLabs] تعذر الاتصال: {exc}")

    edge_voice = voice_cfg.get("edge_tts_voice", "ar-SA-HamedNeural")
    edge_rate = voice_cfg.get("edge_tts_rate", "+6%")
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

    raise RuntimeError("فشل توليد التعليق الصوتي.")


def run_ffmpeg(cmd: List[str]) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("برنامج ffmpeg غير مثبت على النظام.")
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"فشل FFmpeg:\n{proc.stderr[-1200:]}")


def render_pro_motion_video(script_data: Dict[str, Any], articles: List[Dict[str, str]], config: Dict[str, Any]) -> Path:
    scenes = script_data.get("scenes", [])
    fps = int(config.get("fps", 30))
    width = int(config.get("width", 1080))
    height = int(config.get("height", 1920))

    news_images: List[bytes] = []
    if config.get("visuals", {}).get("use_real_news_images", True):
        for art in articles[:6]:
            img_b = extract_og_image_from_url(art.get("link", ""))
            if img_b:
                news_images.append(img_b)
            if len(news_images) >= 1:
                break

    prepared_scenes: List[Dict[str, Any]] = []
    topic_short = script_data.get("topic", "تقرير الذكاء الاصطناعي")[:26]
    for idx, scene in enumerate(scenes):
        print(f"   [تجهيز مشهد {idx + 1}/{len(scenes)}] الصوت + الصور التحريرية...")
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
                "source_label": scene.get("source_label", "رصد تقني"),
                "narration": scene.get("narration", ""),
                "image_data_uri": img_uri
            }
        })

    segment_files: List[Path] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(STUDIO_TEMPLATE.resolve().as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")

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

    final_mp4 = BUILD_DIR / "final_editorial_short.mp4"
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
    title = script_data.get("title", "تقرير الذكاء الاصطناعي اليومي #shorts")[:95]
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
    print(f"[نجاح] تم نشر التقرير التحريري بنجاح! الرابط: https://www.youtube.com/shorts/{video_id}")
    return video_id


def main() -> None:
    print("=== بدء تشغيل الاستوديو التحريري الفاخر v3.0 ===")
    config = load_config()
    past_titles = load_history()

    print("1. رصد أحدث إطلاقات وأخبار الذكاء الاصطناعي اليوم...")
    articles = fetch_breaking_ai_news()
    print(f"   تم رصد {len(articles)} خبر/إطلاق حديث.")

    print("2. كتابة التقرير التحريري الرصين...")
    script_data = generate_breaking_ai_script(config, past_titles, articles)
    print(f"   العنوان: {script_data.get('title')}")

    print("3. الريندر التحريري الفاخر (بيج، أسود، أبيض، بني @ 30fps)...")
    final_video = render_pro_motion_video(script_data, articles, config)

    print("4. الرفع المباشر إلى يوتيوب عبر YouTube Data API v3...")
    video_id = upload_video_to_youtube(final_video, script_data, config)

    print("5. حفظ المقطع في السجل لمنع التكرار...")
    save_to_history(video_id, script_data)
    print("=== تمت المهمة بنجاح 100% ===")


if __name__ == "__main__":
    main()

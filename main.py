import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
TOPICS = json.loads((ROOT / "topics_30_days.json").read_text(encoding="utf-8"))
HISTORY_PATH = ROOT / "history.json"
OUT_DIR = ROOT / "output"
OUT_DIR.mkdir(exist_ok=True)


def load_history() -> dict:
    if HISTORY_PATH.exists():
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    return {"published_days": [], "episodes": []}


def save_history(data: dict) -> None:
    HISTORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def humanize_arabic_text(text: str) -> str:
    """Strip invisible chars, em-dashes, and AI clichés per ig-human rules."""
    for ch in ["\u200b", "\u200c", "\u200d", "\ufeff", "\u00ad", "\u2060"]:
        text = text.replace(ch, "")
    text = text.replace("—", "، ").replace("–", " - ")
    slop = ["في عالم اليوم", "في هذا الفيديو سنتعرف", "لا تنسَ الاشتراك وتفعيل الجرس", "توقف عن التمرير"]
    for phrase in slop:
        text = text.replace(phrase, "")
    return re.sub(r"\s{2,}", " ", text).strip()


def pick_next_topic(day_override: int | None = None) -> dict | None:
    history = load_history()
    done = set(history.get("published_days", []))
    if day_override:
        for item in TOPICS:
            if item["day"] == day_override:
                return item
        raise ValueError(f"Day {day_override} not found in topics_30_days.json")
    for item in TOPICS:
        if item["day"] not in done:
            return item
    return None


def generate_episode_script(topic: dict) -> dict:
    """Use Gemini API to craft a tight 32-38s Gulf/Saudi editorial script + visual beats + IG/YT metadata."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    fallback = {
        "voiceover": (
            f"{topic['spoken_hook']} "
            f"السبب بسيط: {topic['topic']}. "
            f"بدل ما تضيع وقتك في الطريقة التقليدية، ركّز على الخطوة العملية الواضحة اللي تعطيك نتيجة فورية وتوفر ساعات كل أسبوع. "
            f"{topic['cta']}"
        ),
        "scenes": [
            {"kicker": "المشكلة", "headline": topic["on_screen_hook"], "detail": topic["topic"]},
            {"kicker": "القاعدة العملية", "headline": topic["stat"], "detail": "اختصر الخطوات وركّز على النتيجة القابلة للقياس."},
            {"kicker": "التطبيق الفوري", "headline": "ابدأ اليوم", "detail": topic["cta"]},
        ],
        "hook_cards": [topic["stat"], "فكرة واحدة مركّزة", "نتيجة في 35 ثانية"],
        "formula_ar": "سَطر اليوم",
        "yt_title": f"{topic['on_screen_hook']} #Shorts",
        "caption": f"{topic['spoken_hook']}\n\n{topic['topic']}.\n\n{topic['cta']}\n\n#ذكاء_اصطناعي #تقنية #سَطر #ريادة #انتاجية",
        "tags": ["ذكاء اصطناعي", "تقنية", "سَطر", "ريلز", "شورتس"],
    }
    if not api_key:
        print("GEMINI_API_KEY not set; using structured editorial script.")
        return fallback

    prompt = f"""أنت كاتب سكريبتات تحريري سعودي/خليجي لحساب «سَطر» (@satr.sa0) بأسلوب هادئ وذكي يشبه أسلوب «ثمانية».
المطلوب إنتاج حلقة ريلز/شورتس مدتها 32-38 ثانية فقط (حوالي 65 إلى 80 كلمة منطوقة).
الفكرة: {topic['topic']}
الهوك المنطوق الإلزامي في أول جملة: {topic['spoken_hook']}
العنوان البصري القصير: {topic['on_screen_hook']}
الرقم/الإحصائية: {topic['stat']}
الدعوة في النهاية: {topic['cta']}

القواعد الصارمة:
1. ابدأ بالهوك المنطوق فورًا بدون أي سلام أو مقدمة.
2. لغة عربية بيضاء/سعودية راقية، جمل قصيرة، إيقاع بشري طبيعي.
3. لا تستخدم علامة الشرطة الطويلة (—) أو عبارات ذكاء اصطناعي مبتذلة.
4. الكابشن يبدأ بسطر قوي تحت 120 حرفًا، وبحد أقصى 5 هاشتاقات فقط.
5. أرجع JSON صالح فقط بالمفاتيح:
   voiceover (string),
   formula_ar (string, 2-3 words),
   hook_cards (array of 3 short strings, <=4 words each),
   scenes (array of 3-4 objects with kicker, headline <=6 words, detail <=14 words),
   yt_title (string <=65 chars ending with #Shorts),
   caption (string),
   tags (array of 5 strings).
"""
    try:
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        data = json.loads(resp.text)
        data["voiceover"] = humanize_arabic_text(data["voiceover"])
        data["caption"] = humanize_arabic_text(data["caption"])
        return data
    except Exception as exc:
        print(f"Gemini script generation failed ({exc}); using structured fallback.")
        return fallback


def synthesize_voiceover(text: str, out_mp3: Path) -> str:
    """
    Generate calm, realistic human Arabic voiceover:
    1) ElevenLabs Eleven v4 (fallback to eleven_multilingual_v2 if tier limits v4)
    2) Fish Audio S2.1 Pro (s2.1-pro-free / drama-3)
    Strictly NO robotic default TTS fallback.
    """
    el_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    el_cfg = CONFIG["voice"]["elevenlabs"]
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip() or el_cfg["voice_id"]

    if el_key:
        for model_id in [el_cfg["model_id"], el_cfg["fallback_model_id"]]:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
            headers = {
                "xi-api-key": el_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            }
            payload = {
                "text": text,
                "model_id": model_id,
                "voice_settings": {
                    "stability": el_cfg["stability"],
                    "similarity_boost": el_cfg["similarity_boost"],
                    "style": el_cfg["style"],
                    "use_speaker_boost": True,
                },
            }
            r = requests.post(url, headers=headers, json=payload, timeout=90)
            if r.status_code == 200 and len(r.content) > 2000:
                out_mp3.write_bytes(r.content)
                print(f"Voiceover generated via ElevenLabs ({model_id}).")
                return f"elevenlabs:{model_id}"
            print(f"ElevenLabs {model_id} returned HTTP {r.status_code}: {r.text[:220]}")

    fish_key = os.getenv("FISH_AUDIO_API_KEY", "").strip()
    fish_cfg = CONFIG["voice"]["fish_audio"]
    if fish_key:
        fish_model = os.getenv("FISH_AUDIO_MODEL", "").strip() or fish_cfg["model"]
        fish_ref = os.getenv("FISH_AUDIO_VOICE_ID", "").strip() or fish_cfg.get("reference_id", "")
        headers = {
            "Authorization": f"Bearer {fish_key}",
            "Content-Type": "application/json",
            "model": fish_model,
        }
        payload = {"text": text, "format": fish_cfg["format"], "latency": fish_cfg["latency"]}
        if fish_ref:
            payload["reference_id"] = fish_ref
        r = requests.post("https://api.fish.audio/v1/tts", headers=headers, json=payload, timeout=90)
        if r.status_code == 200 and len(r.content) > 2000:
            out_mp3.write_bytes(r.content)
            print(f"Voiceover generated via Fish Audio ({fish_model}).")
            return f"fish_audio:{fish_model}"
        print(f"Fish Audio {fish_model} returned HTTP {r.status_code}: {r.text[:220]}")

    raise RuntimeError(
        "Voiceover synthesis failed: provide ELEVENLABS_API_KEY or FISH_AUDIO_API_KEY in GitHub Secrets. "
        "Robotic fallback TTS is intentionally disabled."
    )


def get_audio_duration(mp3_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(mp3_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def render_video(topic: dict, episode: dict, audio_mp3: Path, out_mp4: Path) -> None:
    w = CONFIG["video"]["width"]
    h = CONFIG["video"]["height"]
    fps = CONFIG["video"]["fps"]
    duration = max(get_audio_duration(audio_mp3) + 0.8, 12.0)
    total_frames = int(duration * fps)

    render_data = {
        "day": topic["day"],
        "formula_ar": episode.get("formula_ar", "سَطر اليوم"),
        "archetype": topic["archetype"],
        "stat": topic["stat"],
        "on_screen_hook": topic["on_screen_hook"],
        "topic": topic["topic"],
        "cta": topic["cta"],
        "hook_cards": episode.get("hook_cards", []),
        "scenes": episode.get("scenes", []),
    }

    frames_dir = OUT_DIR / f"frames_day_{topic['day']:02d}"
    frames_dir.mkdir(exist_ok=True)
    template_uri = (ROOT / "studio" / "template.html").resolve().as_uri()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        page.goto(template_uri, wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")
        for f_idx in range(total_frames):
            t = f_idx / fps
            page.evaluate("([t, dur, data]) => window.renderAt(t, dur, data)", [t, duration, render_data])
            page.screenshot(path=str(frames_dir / f"frame_{f_idx:05d}.png"), type="png")
        browser.close()

    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", str(frames_dir / "frame_%05d.png"),
        "-i", str(audio_mp3),
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    print(f"Rendered final MP4: {out_mp4} ({duration:.1f}s @ {fps}fps)")


def upload_to_youtube(mp4_path: Path, episode: dict) -> str | None:
    cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    rtok = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        print("YouTube secrets missing; skipping YouTube Shorts upload.")
        return None

    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": episode["yt_title"][:100],
            "description": episode["caption"],
            "tags": episode.get("tags", ["ذكاء اصطناعي", "سَطر"]),
            "categoryId": CONFIG["youtube"]["category_id"],
            "defaultLanguage": CONFIG["youtube"]["default_language"],
        },
        "status": {
            "privacyStatus": CONFIG["youtube"]["privacy_status"],
            "selfDeclaredMadeForKids": CONFIG["youtube"]["made_for_kids"],
        },
    }
    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = req.execute()
    vid = resp.get("id")
    print(f"Published YouTube Short: https://youtube.com/shorts/{vid}")
    return f"https://youtube.com/shorts/{vid}"


def upload_to_instagram(video_url: str, caption: str) -> str | None:
    ig_user_id = os.getenv("IG_USER_ID", "").strip() or CONFIG["brand"]["ig_user_id"]
    ig_token = os.getenv("IG_ACCESS_TOKEN", "").strip()
    composio_key = os.getenv("COMPOSIO_API_KEY", "").strip()
    api_ver = CONFIG["instagram"]["graph_api_version"]

    if not video_url:
        print("No public video_url provided; skipping Instagram Reels publish.")
        return None

    if ig_token:
        create_url = f"https://graph.instagram.com/{api_ver}/{ig_user_id}/media"
        r = requests.post(
            create_url,
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": ig_token,
            },
            timeout=60,
        )
        r.raise_for_status()
        creation_id = r.json()["id"]
        print(f"Instagram container created: {creation_id}. Polling status...")

        for _ in range(30):
            st = requests.get(
                f"https://graph.instagram.com/{api_ver}/{creation_id}",
                params={"fields": "status_code", "access_token": ig_token},
                timeout=30,
            ).json()
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code == "ERROR":
                raise RuntimeError(f"Instagram container processing error: {st}")
            time.sleep(5)

        pub = requests.post(
            f"https://graph.instagram.com/{api_ver}/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": ig_token},
            timeout=60,
        )
        pub.raise_for_status()
        media_id = pub.json().get("id")
        print(f"Published Instagram Reel (@satr.sa0): media_id={media_id}")
        return media_id

    if composio_key:
        headers = {"x-api-key": composio_key, "Content-Type": "application/json"}
        entity_id = os.getenv("COMPOSIO_USER_ID", "default")
        c_resp = requests.post(
            "https://backend.composio.dev/api/v3/tools/execute/INSTAGRAM_POST_IG_USER_MEDIA",
            headers=headers,
            json={
                "user_id": entity_id,
                "arguments": {
                    "ig_user_id": ig_user_id,
                    "media_type": "REELS",
                    "video_url": video_url,
                    "caption": caption,
                    "share_to_feed": True,
                },
            },
            timeout=90,
        )
        c_resp.raise_for_status()
        c_data = c_resp.json().get("data", {})
        creation_id = c_data.get("id") or c_data.get("data", {}).get("id")
        if not creation_id:
            raise RuntimeError(f"Composio IG container failed: {c_resp.text[:300]}")

        p_resp = requests.post(
            "https://backend.composio.dev/api/v3/tools/execute/INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
            headers=headers,
            json={
                "user_id": entity_id,
                "arguments": {
                    "ig_user_id": ig_user_id,
                    "creation_id": str(creation_id),
                    "max_wait_seconds": 180,
                },
            },
            timeout=240,
        )
        p_resp.raise_for_status()
        p_data = p_resp.json().get("data", {})
        media_id = p_data.get("id") or p_data.get("data", {}).get("id")
        print(f"Published Instagram Reel via Composio (@satr.sa0): media_id={media_id}")
        return str(media_id)

    print("Neither IG_ACCESS_TOKEN nor COMPOSIO_API_KEY set; skipping Instagram Reels publish.")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["render", "publish", "all"], default="all")
    ap.add_argument("--day", type=int, default=None)
    ap.add_argument("--video-url", type=str, default="")
    args = ap.parse_args()

    topic = pick_next_topic(args.day)
    if not topic:
        print("All 30 days of سَطر have been published! Campaign complete.")
        sys.exit(0)

    day = topic["day"]
    meta_path = OUT_DIR / f"day_{day:02d}.json"
    mp3_path = OUT_DIR / f"day_{day:02d}.mp3"
    mp4_path = OUT_DIR / f"day_{day:02d}.mp4"

    if args.stage in ("render", "all"):
        episode = generate_episode_script(topic)
        voice_used = synthesize_voiceover(episode["voiceover"], mp3_path)
        render_video(topic, episode, mp3_path, mp4_path)
        meta_path.write_text(
            json.dumps({"day": day, "topic": topic, "episode": episode, "voice": voice_used}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        gh_out = os.getenv("GITHUB_OUTPUT")
        if gh_out:
            with open(gh_out, "a", encoding="utf-8") as fh:
                fh.write(f"day={day}\n")
                fh.write(f"mp4_path={mp4_path}\n")

    if args.stage in ("publish", "all"):
        saved = json.loads(meta_path.read_text(encoding="utf-8"))
        episode = saved["episode"]
        yt_url = upload_to_youtube(mp4_path, episode)
        ig_id = upload_to_instagram(args.video_url, episode["caption"])

        history = load_history()
        if day not in history["published_days"]:
            history["published_days"].append(day)
        history["episodes"].append({
            "day": day,
            "formula": topic["formula"],
            "hook": topic["on_screen_hook"],
            "voice": saved["voice"],
            "youtube_url": yt_url,
            "instagram_media_id": ig_id,
            "published_at": datetime.now(timezone.utc).isoformat(),
        })
        save_history(history)
        print(f"Day {day:02d} recorded in history.json.")


if __name__ == "__main__":
    main()

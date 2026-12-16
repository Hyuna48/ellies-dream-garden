"""승인된 기획안의 가사로 ElevenLabs Music 노래를 여러 버전 만든다.

사용: python -m pipeline.song ep01
결과: assets/songs/<id>/v1.mp3 ... 와 versions.json
"""
import json
import os
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.elevenlabs.io/v1/music"

BASE_NEG = ["rock", "EDM", "heavy drums", "distorted guitar", "shouting", "fast tempo",
            "aggressive", "dark", "scary", "loud bass drops"]

VERSIONS = [
    {"name": "v1", "label": "우쿨렐레·실로폰, 따뜻한 여성 보컬",
     "styles": ["gentle Korean children's nursery song", "warm soft female vocal", "slow tempo around 92 bpm",
                "ukulele", "glockenspiel", "soft piano", "light hand claps", "calm and cozy", "simple sing-along melody"]},
    {"name": "v2", "label": "오르골·어쿠스틱 기타, 부드러운 합창",
     "styles": ["soft Korean nursery song for toddlers", "gentle sweet vocals with a small soft choir on the chorus",
                "slow tempo around 88 bpm", "music box", "acoustic guitar", "light shaker", "warm and dreamy",
                "easy to sing along"]},
    {"name": "v3", "label": "마림바·현악, 밝지만 차분한 율동곡",
     "styles": ["cheerful but calm Korean kids dance song", "friendly clear female vocal", "moderate tempo around 100 bpm",
                "marimba", "pizzicato strings", "soft bass", "hand claps on beats", "warm and playful",
                "clear simple rhythm for toddler hand movements"]},
]


def sung_sections(lyrics: str) -> list[dict]:
    """가사에서 노래로 부를 줄만 뽑는다. (지시문) 제거, [나레이션] 줄은 반주만 있는 구간으로."""
    sections, cur = [], None
    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line:
            continue
        head = re.match(r"^\[(.+?)\]\s*(\(.*\))?\s*$", line)
        if head and head.group(1) != "나레이션":
            cur = {"name": head.group(1), "lines": []}
            sections.append(cur)
            continue
        if line.startswith("[나레이션]"):
            sections.append({"name": "narration break", "lines": []})
            cur = {"name": cur["name"] + " (cont.)", "lines": []} if cur else None
            if cur:
                sections.append(cur)
            continue
        text = re.sub(r"\([^)]*\)", "", line)
        text = text.replace('"', "").strip()
        text = re.sub(r"\s+", " ", text)
        if line.endswith("(짝짝)"):
            text += " 짝짝!"
        if text and cur is not None:
            cur["lines"].append(text)
    return [s for s in sections if s["lines"] or s["name"] == "narration break"]


def section_ms(sec: dict) -> int:
    if sec["name"] == "narration break":
        return 6000
    return max(6000, min(60000, 5200 * len(sec["lines"])))


def compose(plan: dict, ver: dict, api_key: str) -> tuple[bytes, str]:
    secs = sung_sections(plan["lyrics_ko"])
    sections = [{"section_name": "Intro", "positive_local_styles": ["soft instrumental intro"],
                 "negative_local_styles": [], "duration_ms": 6000, "lines": []}]
    for s in secs:
        if s["name"] == "narration break":
            sections.append({"section_name": "Instrumental break", "positive_local_styles": ["quiet soft instrumental, no vocals"],
                             "negative_local_styles": ["vocals"], "duration_ms": 6000, "lines": []})
        else:
            local = ["bright full chorus, everyone sings, hand claps"] if "후렴" in s["name"] else ["gentle verse"]
            sections.append({"section_name": s["name"][:100], "positive_local_styles": local,
                             "negative_local_styles": [], "duration_ms": section_ms(s), "lines": s["lines"][:30]})
    sections.append({"section_name": "Outro", "positive_local_styles": ["soft gentle ending"],
                     "negative_local_styles": [], "duration_ms": 6000, "lines": []})
    body = {"model_id": "music_v1",
            "composition_plan": {"positive_global_styles": ver["styles"], "negative_global_styles": BASE_NEG,
                                 "sections": sections}}
    r = requests.post(API, params={"output_format": "mp3_44100_128"}, json=body,
                      headers={"xi-api-key": api_key}, timeout=600)
    if r.status_code != 200:
        raise SystemExit(f"ElevenLabs 오류 {r.status_code}: {r.text[:500]}")
    return r.content, r.headers.get("song-id", "")


def main(plan_id: str, only: str = "") -> None:
    data = json.loads((ROOT / "plans" / f"{plan_id}.json").read_text(encoding="utf-8"))
    if data.get("status") != "approved":
        raise SystemExit(f"{plan_id} 은 아직 승인되지 않았어요 (status={data.get('status')})")
    out = ROOT / "assets" / "songs" / plan_id
    out.mkdir(parents=True, exist_ok=True)
    key = os.environ["ELEVENLABS_API_KEY"].strip()
    vfile = out / "versions.json"
    old = json.loads(vfile.read_text(encoding="utf-8")) if vfile.exists() else []
    results = []
    for ver in VERSIONS:
        if only and ver["name"] not in only.split(","):
            continue
        audio, song_id = compose(data["plan"], ver, key)
        (out / f"{ver['name']}.mp3").write_bytes(audio)
        results.append({"version": ver["name"], "label": ver["label"], "song_id": song_id, "bytes": len(audio)})
        print(ver["name"], len(audio), "bytes")
    done = {r["version"] for r in results}
    merged = sorted([o for o in old if o["version"] not in done] + results, key=lambda r: r["version"])
    vfile.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "latest.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")

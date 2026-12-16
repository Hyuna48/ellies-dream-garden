"""캐릭터별 목소리 노래 만들기.

1) 가사를 화자별 파트로 나눠 파트마다 구간을 정한 밝은 곡을 생성 (ElevenLabs Music)
2) 보컬과 반주 분리 (stem separation)
3) 파트마다 보컬을 잘라 캐릭터 목소리로 변환 (Voice Changer v2, singing)
4) 반주와 다시 합침 (ffmpeg)

사용: python -m pipeline.song_voices ep01 [--until-first-chorus]
"""
import io
import json
import os
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://api.elevenlabs.io/v1"
SPEAKERS = {"엘리": "ellie", "메이": "mei", "로지": "rosie", "릴리": "lily", "재키": "jackie", "토리": "tori",
            "다같이": "all", "친구들": "all", "모두": "all"}
STYLES = ["bright upbeat Korean children's song", "happy and bouncy", "around 116 bpm", "major key",
          "xylophone", "ukulele", "glockenspiel", "toy piano", "hand claps", "cute cheerful vocals",
          "fun easy sing-along melody", "warm and friendly, not overstimulating"]
NEG = ["slow ballad", "sad", "dark", "heavy rock", "EDM drops", "screaming", "harsh", "distortion",
       "deep male vocals", "operatic"]
MS_PER_LINE = 4600
MODEL = os.environ.get("MUSIC_MODEL", "music_v1")
STYLES_V2 = ["Korean nursery rhyme for toddlers", "very simple catchy repetitive melody in a narrow note range",
             "classic children's song feel", "major key", "around 108 bpm",
             "clear, pure, sweet bright female vocal, innocent and cheerful",
             "glockenspiel", "ukulele", "soft toy piano", "light hand claps", "warm and gentle"]
NEG_V2 = ["male vocals", "deep voice", "rap", "autotune", "complex melody", "jazz chords", "minor key",
          "sad", "dark", "heavy drums", "EDM", "screaming", "distortion"]


def H():
    return {"xi-api-key": os.environ["ELEVENLABS_API_KEY"].strip()}


def speaker_of(tag: str, default: str) -> str:
    for k, v in SPEAKERS.items():
        if tag.startswith(k):
            return v
    return default


def parse_parts(lyrics: str, until_first_chorus: bool = False) -> list[dict]:
    """[{speaker, lines, section}] 순서대로. 나레이션은 speaker='narration'."""
    parts, section, default, first_chorus, chorus_seen = [], "", "all", [], False
    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line:
            continue
        head = re.match(r"^\[(.+?)\]\s*(?:\((.*?)\))?\s*$", line)
        if head and head.group(1) != "나레이션":
            if until_first_chorus and chorus_seen:
                break
            section = head.group(1)
            note = head.group(2) or ""
            default = speaker_of(note, "all")
            if "후렴" in section:
                if "같음" in note and first_chorus:
                    parts.extend(json.loads(json.dumps(first_chorus)))
                    chorus_seen = True
                    continue
            continue
        if line.startswith("[나레이션]"):
            parts.append({"speaker": "narration", "lines": [], "section": section})
            continue
        m = re.match(r"^\(([^)]*)\)\s*(.*)$", line)
        spk, text = (speaker_of(m.group(1), default), m.group(2)) if m else (default, line)
        text = re.sub(r"\([^)]*\)", "", text).replace('"', "").strip()
        if line.endswith("(짝짝)"):
            text += " 짝짝!"
        if not text:
            continue
        if parts and parts[-1]["speaker"] == spk and parts[-1]["section"] == section:
            parts[-1]["lines"].append(text)
        else:
            parts.append({"speaker": spk, "lines": [text], "section": section})
        if "후렴" in section:
            chorus_seen = True
            if not any(p is parts[-1] for p in first_chorus):
                first_chorus.append(parts[-1]) if parts[-1] not in first_chorus else None
    return parts


def durations(parts):
    out = []
    for p in parts:
        if p["speaker"] == "narration":
            out.append(6000)
        else:
            n = len(p["lines"])
            short = all(len(l) <= 6 for l in p["lines"])
            out.append(max(3000, (2600 if short else MS_PER_LINE) * n))
    return out


def compose_v2(parts, durs) -> tuple[bytes, dict]:
    chunks = [{"text": "[Intro] {short bright instrumental}", "duration_ms": 4000,
               "positive_styles": STYLES_V2, "negative_styles": NEG_V2}]
    for i, (p, d) in enumerate(zip(parts, durs)):
        if p["speaker"] == "narration":
            text = "[Break] {soft instrumental only, no vocals}"
        else:
            who = "{everyone sings together}" if p["speaker"] == "all" else "{solo, clear sweet voice}"
            text = f"[{p['section']}] {who}\n" + "\n".join(p["lines"])
        chunks.append({"text": text, "duration_ms": d, "positive_styles": STYLES_V2, "negative_styles": NEG_V2})
    chunks.append({"text": "[Outro] {short happy ending}", "duration_ms": 4000,
                   "positive_styles": STYLES_V2, "negative_styles": NEG_V2})
    body = {"model_id": MODEL, "composition_plan": {"chunks": chunks}, "with_timestamps": True}
    r = requests.post(f"{BASE}/music/detailed", params={"output_format": "mp3_44100_192"}, json=body,
                      headers=H(), timeout=900)
    if r.status_code != 200:
        raise SystemExit(f"노래 생성 오류 {r.status_code}: {r.text[:500]}")
    return split_multipart(r)


def compose(parts, durs) -> tuple[bytes, dict]:
    if MODEL != "music_v1":
        return compose_v2(parts, durs)
    secs = [{"section_name": "Intro", "positive_local_styles": ["short bright instrumental intro"],
             "negative_local_styles": [], "duration_ms": 4000, "lines": []}]
    for i, (p, d) in enumerate(zip(parts, durs)):
        if p["speaker"] == "narration":
            secs.append({"section_name": f"Break {i}", "positive_local_styles": ["soft instrumental only, no vocals"],
                         "negative_local_styles": ["vocals", "singing"], "duration_ms": d, "lines": []})
        else:
            local = ["everyone sings together, full and bright"] if p["speaker"] == "all" else ["solo vocal, clear and cute"]
            secs.append({"section_name": f"{p['section']} {p['speaker']} {i}"[:100], "positive_local_styles": local,
                         "negative_local_styles": [], "duration_ms": d, "lines": p["lines"][:30]})
    secs.append({"section_name": "Outro", "positive_local_styles": ["short happy ending"],
                 "negative_local_styles": [], "duration_ms": 4000, "lines": []})
    body = {"model_id": "music_v1", "respect_sections_durations": True,
            "composition_plan": {"positive_global_styles": STYLES, "negative_global_styles": NEG, "sections": secs}}
    body["with_timestamps"] = True
    r = requests.post(f"{BASE}/music/detailed", params={"output_format": "mp3_44100_192"}, json=body,
                      headers=H(), timeout=900)
    if r.status_code != 200:
        raise SystemExit(f"노래 생성 오류 {r.status_code}: {r.text[:500]}")
    return split_multipart(r)


def split_multipart(r) -> tuple[bytes, dict]:
    """multipart/mixed 응답에서 오디오와 JSON 메타데이터를 꺼낸다."""
    from email.parser import BytesParser
    from email.policy import default
    ctype = r.headers.get("content-type", "")
    msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + r.content)
    audio, meta = b"", {}
    for part in msg.iter_parts():
        payload = part.get_payload(decode=True) or b""
        if part.get_content_type() == "application/json" or payload[:1] in (b"{", b"["):
            meta = json.loads(payload)
        else:
            audio = payload
    if not audio:
        raise SystemExit(f"오디오를 찾지 못했어요. content-type={ctype}")
    return audio, meta


def find_words(obj) -> list[dict]:
    """메타데이터 어딘가의 [{text/word, start, end}] 목록을 찾는다."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        keys = set(obj[0])
        tk = next((k for k in ("word", "text") if k in keys), None)
        sk = next((k for k in ("start_ms", "start", "start_time", "startMs") if k in keys), None)
        ek = next((k for k in ("end_ms", "end", "end_time", "endMs") if k in keys), None)
        if tk and sk and ek:
            scale = 1 if "ms" in sk.lower() else 1000
            words, inside = [], False
            for o in obj:  # {연출 지시} 단어는 부르는 가사가 아니므로 뺀다
                w = str(o[tk])
                if w.startswith("{"):
                    inside = True
                if not inside:
                    words.append({"w": w, "s": float(o[sk]) * scale, "e": float(o[ek]) * scale})
                if w.endswith("}"):
                    inside = False
            return words
    if isinstance(obj, dict):
        for v in obj.values():
            got = find_words(v)
            if got:
                return got
    if isinstance(obj, list):
        for v in obj:
            got = find_words(v)
            if got:
                return got
    return []


def norm(t: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t)


def align(parts, words) -> list[tuple[float, float]]:
    """가사 글자 수로 단어 타임스탬프를 파트에 나눠 준다. 나레이션은 (None, None)."""
    times, i = [], 0
    for p in parts:
        if p["speaker"] == "narration":
            times.append((None, None))
            continue
        need, got, start, end = len(norm("".join(p["lines"]))), 0, None, None
        while i < len(words) and got < need:
            n = len(norm(words[i]["w"]))
            if n:
                start = words[i]["s"] if start is None else start
                end = words[i]["e"]
                got += n
            i += 1
        times.append((start, end))
    return times


def separate(song: Path, work: Path) -> tuple[Path, Path]:
    with open(song, "rb") as f:
        r = requests.post(f"{BASE}/music/stem-separation", params={"output_format": "mp3_44100_192"},
                          files={"file": (song.name, f, "audio/mpeg")}, headers=H(), timeout=900)
    if r.status_code != 200:
        raise SystemExit(f"보컬 분리 오류 {r.status_code}: {r.text[:500]}")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = [n for n in z.namelist() if not n.endswith("/")]
    print("stems:", names)
    stems = work / "stems"
    stems.mkdir(exist_ok=True)
    z.extractall(stems)
    vocal = [stems / n for n in names if "vocal" in n.lower()]
    others = [stems / n for n in names if "vocal" not in n.lower()]
    if not vocal:
        raise SystemExit(f"보컬 파일을 찾지 못했어요: {names}")
    inst = work / "instrumental.wav"
    if len(others) == 1:
        ff(["-i", str(others[0]), str(inst)])
    else:
        args = sum([["-i", str(o)] for o in others], [])
        ff(args + ["-filter_complex", f"amix=inputs={len(others)}:normalize=0", str(inst)])
    return vocal[0], inst


def ff(args):
    subprocess.run(["ffmpeg", "-y", "-v", "error"] + args, check=True)


def ensure_voices(cfg) -> None:
    have = {v["voice_id"] for v in requests.get("https://api.elevenlabs.io/v2/voices", headers=H(),
                                                  params={"page_size": 100}, timeout=30).json().get("voices", [])}
    for key, v in cfg.items():
        if key == "all" or v["voice_id"] in have:
            continue
        r = requests.post(f"{BASE}/voices/add/{v['owner']}/{v['voice_id']}", headers=H(),
                          json={"new_name": f"EDG {key}"}, timeout=30)
        print("add voice", key, r.status_code, r.text[:120])
        if r.status_code == 200:
            v["voice_id"] = r.json().get("voice_id", v["voice_id"])


def convert(seg: Path, voice: dict, out: Path) -> None:
    with open(seg, "rb") as f:
        r = requests.post(f"{BASE}/voice-changer/{voice['voice_id']}", params={"output_format": "mp3_44100_192"},
                          headers=H(), timeout=600, files={"audio": (seg.name, f, "audio/wav")},
                          data={"model_id": "eleven_voice_changer_v2", "voice_changer_mode": "singing",
                                "pitch_shift_semitones": str(voice.get("pitch", 0)),
                                "remove_background_noise": "true"})
    if r.status_code != 200:
        raise SystemExit(f"목소리 변환 오류 {r.status_code}: {r.text[:500]}")
    out.write_bytes(r.content)


def main(plan_id: str, until_first_chorus: bool) -> None:
    data = json.loads((ROOT / "plans" / f"{plan_id}.json").read_text(encoding="utf-8"))
    if data.get("status") != "approved":
        raise SystemExit(f"{plan_id} 은 아직 승인되지 않았어요")
    with open(ROOT / "config/voices.toml", "rb") as f:
        vcfg = tomllib.load(f)
    tag = ("test1" if until_first_chorus else "full") + os.environ.get("TAG_SUFFIX", "")
    work = ROOT / "assets" / "songs" / plan_id / f"src_{tag}"  # 중간 결과 저장: 다시 돌릴 때 재사용
    work.mkdir(parents=True, exist_ok=True)
    out_dir = ROOT / "assets" / "songs" / plan_id
    out_dir.mkdir(parents=True, exist_ok=True)

    parts = parse_parts(data["plan"]["lyrics_ko"], until_first_chorus)
    durs = durations(parts)
    for p, d in zip(parts, durs):
        print(p["speaker"], d, p["lines"])
    song, metaf = work / "song_ts.mp3", work / "song_meta.json"
    if not song.exists():
        audio, meta = compose(parts, durs)
        song.write_bytes(audio)
        metaf.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        for d in ("stems",):
            import shutil
            shutil.rmtree(work / d, ignore_errors=True)
        (work / "instrumental.wav").unlink(missing_ok=True)
    meta = json.loads(metaf.read_text(encoding="utf-8"))
    words = find_words(meta)
    if not words:
        raise SystemExit("단어 타임스탬프를 찾지 못했어요. 메타데이터 키: " + str(list(meta))[:300])
    times = align(parts, words)
    print("timestamps:", [(p["speaker"], t) for p, t in zip(parts, times)])
    vocal = next(iter((work / "stems").glob("vocal*")), None) if (work / "stems").exists() else None
    inst = work / "instrumental.wav"
    if not (vocal and inst.exists()):
        vocal, inst = separate(song, work)
    ensure_voices(vcfg)

    pieces = []
    starts = [t[0] for t in times if t[0] is not None]
    prev_end = 0.0
    for i, (p, (s0, e0)) in enumerate(zip(parts, times)):
        if p["speaker"] != "narration" and s0 is not None:
            nxt = next((x for x in starts if x > s0), None)
            if e0 - s0 < 300:  # 타임스탬프가 뭉개진 짧은 외침: 앞 파트 끝~다음 파트 시작 사이 전체
                t = int(prev_end + 150)
                end = (nxt - 60) if nxt else e0 + 1500
            else:
                t = int(max(prev_end + 50, s0 - 120))
                end = min(e0 + 400, nxt - 60) if nxt else e0 + 600
            prev_end = e0
            d = int(end - t)
            seg = work / f"seg{i:02d}.wav"
            ff(["-ss", f"{t/1000:.3f}", "-t", f"{d/1000:.3f}", "-i", str(vocal), "-ac", "1", str(seg)])
            names = vcfg["all"]["mix"] if p["speaker"] == "all" else [p["speaker"]]
            for name in names:
                o = work / f"seg{i:02d}_{name}.mp3"
                convert(seg, vcfg[name], o)
                pieces.append((o, t, 1.0 / (len(names) ** 0.5)))
    args, filt = ["-i", str(inst)], []
    for k, (o, start, vol) in enumerate(pieces, start=1):
        args += ["-i", str(o)]
        filt.append(f"[{k}:a]aresample=44100,volume={vol:.2f},adelay={start}|{start}[v{k}]")
    mix_in = "[0:a]" + "".join(f"[v{k}]" for k in range(1, len(pieces) + 1))
    filt.append(f"{mix_in}amix=inputs={len(pieces)+1}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5[out]")
    final = out_dir / f"voiced_{tag}.mp3"
    ff(args + ["-filter_complex", ";".join(filt), "-map", "[out]", "-b:a", "192k", str(final)])
    ff(["-i", str(song), "-b:a", "192k", str(out_dir / f"original_{tag}.mp3")])
    (out_dir / f"voiced_{tag}.json").write_text(json.dumps({"parts": parts, "durations_ms": durs},
                                                         ensure_ascii=False, indent=2), encoding="utf-8")
    print("done", final)


if __name__ == "__main__":
    main(sys.argv[1], "--until-first-chorus" in sys.argv)

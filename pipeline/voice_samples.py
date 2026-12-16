"""캐릭터별 말하는 목소리 샘플 만들기 (ElevenLabs TTS).

사용: python -m pipeline.voice_samples
결과: assets/voices/samples/<캐릭터>.mp3
"""
import os
import tomllib
from pathlib import Path

import requests

from .song_voices import H, ensure_voices

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = {
    "ellie": "안녕! 나는 엘리야. 조금 부끄럽지만... 우리 친구 할래?",
    "mei": "자, 다 같이 인사해 볼까요? 이름을 불러 주면 친구가 돼요.",
    "rosie": "나는 로지! 같이 춤출래? 깡충깡충!",
    "lily": "나는 릴리야. 만나서 정말 반가워.",
    "jackie": "짠! 나는 재키! 놀랐지? 미안 미안, 같이 놀자!",
    "jackie_b": "짠! 나는 재키! 놀랐지? 미안 미안, 같이 놀자!",
    "tori": "토리! 토리! 꽥꽥!",
}
MODELS = ["eleven_v3", "eleven_multilingual_v2"]


def tts(voice_id: str, text: str) -> bytes:
    last = ""
    for model in MODELS:
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                          params={"output_format": "mp3_44100_128"}, headers=H(), timeout=120,
                          json={"text": text, "model_id": model, "language_code": "ko"})
        if r.status_code == 200:
            print("  model", model)
            return r.content
        last = f"{model} {r.status_code}: {r.text[:300]}"
        print("  ", last)
    raise SystemExit("TTS 실패: " + last)


def main():
    with open(ROOT / "config/voices.toml", "rb") as f:
        cfg = tomllib.load(f)
    ensure_voices(cfg)
    out = ROOT / "assets" / "voices" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    for key, text in SAMPLES.items():
        print(key, cfg[key]["name"])
        (out / f"{key}.mp3").write_bytes(tts(cfg[key]["voice_id"], text))


if __name__ == "__main__":
    main()

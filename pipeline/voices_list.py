"""ElevenLabs 목소리 후보 목록 출력 (계정 목소리 + 공개 라이브러리 검색)."""
import os
import requests

H = {"xi-api-key": os.environ["ELEVENLABS_API_KEY"].strip()}
r = requests.get("https://api.elevenlabs.io/v2/voices", headers=H, params={"page_size": 100}, timeout=30).json()
print("== 계정 목소리 ==")
for v in r.get("voices", []):
    print(v["voice_id"], "|", v["name"], "|", v.get("category"), "|", v.get("labels"), "|", (v.get("description") or "")[:80])
for q in ["cartoon", "animated character", "cute", "playful", "kind teacher", "korean"]:
    s = requests.get("https://api.elevenlabs.io/v1/shared-voices", headers=H,
                     params={"search": q, "page_size": 15}, timeout=30).json()
    print(f"== 라이브러리: {q} ==")
    for v in s.get("voices", []):
        print(v["public_owner_id"], v["voice_id"], "|", v["name"], "|", v.get("gender"), v.get("age"),
              v.get("language"), v.get("use_case"), "|", (v.get("description") or "")[:90])

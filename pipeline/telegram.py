"""텔레그램 알림과 승인 명령 읽기. 환경변수 TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID 사용.

사용:
  python -m pipeline.telegram send plans/<id>.md
  python -m pipeline.telegram check     # /approve, /revise 명령을 읽어 plans/*.json 상태 갱신
"""
import json
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.telegram.org/bot{token}/{method}"
OFFSET_FILE = ROOT / "plans" / ".telegram_offset"


def call(method: str, **params):
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    r = requests.post(API.format(token=token, method=method), json=params, timeout=30)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not body.get("ok"):
        # 토큰이 로그에 남지 않도록 텔레그램의 설명만 출력
        raise SystemExit(f"텔레그램 {method} 실패 ({r.status_code}): {body.get('description', r.text[:200])}")
    return body["result"]


def chat_id() -> str:
    return os.environ["TELEGRAM_CHAT_ID"].strip()


def send(text: str) -> None:
    for i in range(0, len(text), 4000):
        call("sendMessage", chat_id=chat_id(), text=text[i:i + 4000])


def send_audio(path: str, caption: str = "") -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    with open(path, "rb") as f:
        r = requests.post(API.format(token=token, method="sendAudio"),
                          data={"chat_id": chat_id(), "caption": caption[:1000], "title": Path(path).stem},
                          files={"audio": f}, timeout=120)
    body = r.json()
    if not body.get("ok"):
        raise SystemExit(f"텔레그램 sendAudio 실패 ({r.status_code}): {body.get('description')}")


def send_songs(plan_id: str) -> None:
    folder = ROOT / "assets" / "songs" / plan_id
    latest = folder / "latest.json"
    versions = json.loads((latest if latest.exists() else folder / "versions.json").read_text(encoding="utf-8"))
    send(f"🎵 {plan_id} 노래 {len(versions)}가지가 나왔어요. 들어 보고 마음에 드는 버전을 골라 주세요.\n"
         f"고르기: /song {plan_id} v1 (또는 v2, v3)")
    for v in versions:
        send_audio(str(folder / f"{v['version']}.mp3"), f"{v['version']}: {v['label']}")


def check() -> list[str]:
    """승인된 plan id 목록을 돌려준다. 지정한 채팅방의 메시지만 인정한다."""
    offset = int(OFFSET_FILE.read_text()) if OFFSET_FILE.exists() else 0
    approved = []
    for upd in call("getUpdates", offset=offset, timeout=0):
        offset = upd["update_id"] + 1
        msg = upd.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != chat_id():
            continue
        parts = (msg.get("text") or "").strip().split(maxsplit=2)
        if len(parts) < 2 or parts[0] not in ("/approve", "/revise", "/song"):
            continue
        path = ROOT / "plans" / f"{parts[1]}.json"
        if not path.exists():
            send(f"기획안 {parts[1]} 을 찾지 못했어요.")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if parts[0] == "/song":
            data["song"] = parts[2] if len(parts) > 2 else ""
            send(f"🎵 {parts[1]} 노래는 {data['song']} 로 정했어요.")
        elif parts[0] == "/approve":
            data["status"] = "approved"
            approved.append("approve:" + parts[1])
            send(f"✅ {parts[1]} 승인됨. 제작을 시작할게요.")
        else:
            data["status"] = "revise_requested"
            data["revision_note"] = parts[2] if len(parts) > 2 else ""
            approved.append("revise:" + parts[1])
            send(f"✏️ {parts[1]} 수정 요청을 받았어요. 새 기획안을 만들어 보내 드릴게요.")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    OFFSET_FILE.write_text(str(offset))
    return approved


if __name__ == "__main__":
    if sys.argv[1] == "send":
        send(Path(sys.argv[2]).read_text(encoding="utf-8"))
    elif sys.argv[1] == "songs":
        send_songs(sys.argv[2])
    elif sys.argv[1] == "check":
        print("\n".join(check()))

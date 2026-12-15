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
    r = requests.post(API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method=method), json=params, timeout=30)
    r.raise_for_status()
    return r.json()["result"]


def send(text: str) -> None:
    for i in range(0, len(text), 4000):
        call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text[i:i + 4000])


def check() -> list[str]:
    """승인된 plan id 목록을 돌려준다. 지정한 채팅방의 메시지만 인정한다."""
    offset = int(OFFSET_FILE.read_text()) if OFFSET_FILE.exists() else 0
    approved = []
    for upd in call("getUpdates", offset=offset, timeout=0):
        offset = upd["update_id"] + 1
        msg = upd.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != os.environ["TELEGRAM_CHAT_ID"]:
            continue
        parts = (msg.get("text") or "").strip().split(maxsplit=2)
        if len(parts) < 2 or parts[0] not in ("/approve", "/revise"):
            continue
        path = ROOT / "plans" / f"{parts[1]}.json"
        if not path.exists():
            send(f"기획안 {parts[1]} 을 찾지 못했어요.")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if parts[0] == "/approve":
            data["status"] = "approved"
            approved.append(parts[1])
            send(f"✅ {parts[1]} 승인됨. 제작을 시작할게요.")
        else:
            data["status"] = "revise_requested"
            data["revision_note"] = parts[2] if len(parts) > 2 else ""
            send(f"✏️ {parts[1]} 수정 요청을 받았어요.")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    OFFSET_FILE.write_text(str(offset))
    return approved


if __name__ == "__main__":
    if sys.argv[1] == "send":
        send(Path(sys.argv[2]).read_text(encoding="utf-8"))
    elif sys.argv[1] == "check":
        print("\n".join(check()))

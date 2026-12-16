"""텔레그램 연결 점검: 봇 이름, 봇에게 말을 건 채팅 목록과 저장된 CHAT_ID 비교 (숫자는 끝 3자리만 표시)."""
import os
import requests

tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
cid = os.environ["TELEGRAM_CHAT_ID"].strip()
base = f"https://api.telegram.org/bot{tok}/"
me = requests.get(base + "getMe", timeout=20).json()
print("봇:", "@" + me["result"]["username"] if me.get("ok") else me.get("description"))
print("저장된 CHAT_ID: 길이", len(cid), "끝 3자리", cid[-3:], "숫자인가", cid.lstrip("-").isdigit())
ups = requests.get(base + "getUpdates", timeout=20).json().get("result", [])
seen = {}
for u in ups:
    c = (u.get("message") or {}).get("chat") or {}
    if c:
        seen[str(c["id"])] = c.get("type")
print("봇에게 메시지를 보낸 채팅:", len(seen))
for k, t in seen.items():
    print(" -", t, "끝 3자리", k[-3:], "일치" if k == cid else "불일치")

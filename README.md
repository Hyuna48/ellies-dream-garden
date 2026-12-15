# 엘리의 꿈의 정원 (Ellie's Dream Garden) 자동 제작

주제 하나만 넣으면 클라우드(GitHub Actions)에서 동요 에피소드를 기획, 제작해 유튜브에 **비공개**로 올립니다. PC는 필요 없고 휴대폰으로 확인합니다.

## 흐름
1. **기획안 만들기**: Actions 탭 → "1. 기획안 만들기" → Run workflow → 주제 입력
2. 텔레그램으로 가사·후렴·배울 점이 옵니다. `/approve <ID>` 또는 `/revise <ID> 바꿀 내용` 으로 답장 (**1차 승인**)
3. **승인 확인**이 3시간마다 돌며 승인된 기획안의 제작을 시작합니다 (Actions에서 바로 실행도 가능)
4. **제작**: 노래, 영상, 한/영 자막, 롱폼 16:9 + 쇼츠 9:16, 비공개 업로드 (구현 중)
5. YouTube Studio 앱에서 보고 직접 공개 (**2차 승인**)

## 필요한 Secrets (Settings → Secrets and variables → Actions)
`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`

키는 이 저장소 코드나 채팅에 절대 적지 말고 Secrets에만 넣으세요.

## 폴더
- `docs/world-bible.md` 세계관과 톤 규칙 (모든 생성의 기준)
- `docs/episodes.md` 1~50화 주제 목록
- `config/channel.toml` 채널 설정, 예산 한도
- `pipeline/` 단계별 코드
- `plans/` 기획안과 승인 상태

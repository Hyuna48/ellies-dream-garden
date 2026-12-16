"""1단계: 주제 하나로 동요 기획안(가사, 후렴, 교육 포인트, 장면, 메타데이터)을 만든다.

사용: python -m pipeline.plan "양치 노래"
결과: plans/<id>.json 과 plans/<id>.md (텔레그램 승인용 요약)
"""
import json
import re
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
BETAS = ["server-side-fallback-2026-07-01"]


class Line(BaseModel):
    speaker: str = Field(description="말하는 캐릭터: ellie, mei, rosie, lily, jackie, tori 중 하나")
    text_ko: str = Field(description="한국어 대사. 15자 안팎으로 짧게. 토리는 옹알이·한두 단어")
    text_en: str = Field(description="영어 자막")
    emotion: str = Field(description="말투, 예: shy, cheerful, gentle")


class Scene(BaseModel):
    no: int
    seconds: str = Field(description="대략 구간, 예: 0-5")
    location: str = Field(description="무지개 마을 안의 장소")
    action_ko: str = Field(description="장면 설명 (한국어): 누가 무엇을 하는지, 몸짓과 표정")
    video_prompt_en: str = Field(description="영상 생성용 영어 묘사. 캐릭터 이름, 행동, 표정, 카메라. 글자·자막 금지")
    dialogue: list[Line] = Field(description="이 장면의 대사 0~3줄")
    sfx: list[str] = Field(description="부드러운 효과음, 영어로 짧게")


class Metadata(BaseModel):
    title: str
    description: str
    hashtags: list[str]


class StoryPlan(BaseModel):
    topic: str
    title_ko: str = Field(description="에피소드 제목")
    lesson_ko: str = Field(description="이번 편에서 아이가 배우는 한 가지 (인성 또는 생활 습관)")
    catchphrase_ko: str = Field(description="반복되는 한 마디, 4~8자")
    english_word: str = Field(description="마지막 정리에서 배울 영어 단어 하나와 뜻, 예: hello (안녕)")
    synopsis_ko: str = Field(description="줄거리 3~5문장")
    characters: list[str]
    scenes: list[Scene] = Field(description="8~14개 장면, 합계 2~3분")
    bgm_prompt_en: str = Field(description="가사 없는 배경음악 프롬프트. 템포, 악기, 분위기. 기존 곡 언급 금지")
    shorts_cut_seconds: str = Field(description="쇼츠 9:16로 잘라 쓸 구간, 예: 40-75")
    metadata_ko: Metadata
    metadata_en: Metadata
    safety_check: str = Field(description="유사성/안전 점검 결과 한 줄")


SongPlan = StoryPlan  # 예전 이름 호환


def load_config() -> dict:
    with open(ROOT / "config/channel.toml", "rb") as f:
        return tomllib.load(f)


def system_prompt() -> str:
    bible = (ROOT / "docs/world-bible.md").read_text(encoding="utf-8")
    return (
        "당신은 2~5세 유아용 3D 스토리 애니메이션 채널의 작가입니다. "
        "아래 세계관 문서를 반드시 따르고, 기존 만화·동화의 줄거리, 대사, 캐릭터를 베끼지 마세요. "
        "대사는 짧고 쉽게, 몸짓만 봐도 이해되게 쓰세요. "
        "사실 정보는 정확해야 하며, 무섭거나 위험한 행동을 따라 하게 만드는 내용은 넣지 않습니다.\n\n"
        + bible
    )


def make_plan(topic: str, cfg: dict, previous: dict | None = None, note: str = "") -> StoryPlan:
    import anthropic

    ask = f"주제: {topic}\n대상: {cfg['channel']['target_age']}\n새 에피소드 기획안을 만들어 주세요."
    if previous:
        ask = (f"아래는 이전 기획안입니다.\n{json.dumps(previous, ensure_ascii=False)}\n\n"
               f"담당자의 수정 요청: {note}\n\n요청을 반영해 기획안 전체를 다시 써 주세요. "
               "요청과 관계없는 좋은 부분은 유지하세요.")

    client = anthropic.Anthropic()
    resp = client.beta.messages.parse(
        model=cfg["plan"]["model"],
        max_tokens=16000,
        system=system_prompt(),
        messages=[{"role": "user", "content": ask}],
        output_format=StoryPlan,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": cfg["plan"]["effort"]},
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"기획안 생성 실패 (stop_reason={resp.stop_reason})")
    return resp.parsed_output


NAMES = {"ellie": "엘리", "mei": "메이", "rosie": "로지", "lily": "릴리", "jackie": "재키", "tori": "토리"}


def script_text(p: StoryPlan) -> str:
    out = []
    for sc in p.scenes:
        out.append(f"#{sc.no} ({sc.seconds}초) {sc.action_ko}")
        for ln in sc.dialogue:
            out.append(f"  {NAMES.get(ln.speaker, ln.speaker)}: {ln.text_ko}")
    return "\n".join(out)


def summary_md(plan_id: str, p: StoryPlan) -> str:
    return (
        f"🐘 새 기획안: {p.title_ko}\nID: {plan_id}\n\n"
        f"배울 점: {p.lesson_ko}\n반복 한 마디: {p.catchphrase_ko}\n영어 단어: {p.english_word}\n"
        f"등장: {', '.join(p.characters)}\n\n줄거리\n{p.synopsis_ko}\n\n장면과 대사\n{script_text(p)}\n\n"
        f"제목: {p.metadata_ko.title}\n점검: {p.safety_check}\n\n"
        f"승인하려면 /approve {plan_id}\n수정 요청은 /revise {plan_id} 바꿀 내용"
    )


def main(topic: str, revise_id: str = "", note: str = "") -> Path:
    cfg = load_config()
    history = []
    if revise_id:  # 기존 기획안 수정
        plan_id = revise_id
        old = json.loads((ROOT / "plans" / f"{plan_id}.json").read_text(encoding="utf-8"))
        note = note or old.get("revision_note", "")
        history = old.get("history", []) + [{"plan": old["plan"], "note": note}]
        plan = make_plan(old["plan"]["topic"], cfg, previous=old["plan"], note=note)
    else:
        plan = make_plan(topic, cfg)
        ep = re.match(r"\s*(\d+)\s*화", topic)
        if ep:  # "3화 ..." 처럼 시작하면 짧은 ID ep03
            plan_id = f"ep{int(ep.group(1)):02d}"
        else:
            plan_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    out = ROOT / "plans" / f"{plan_id}.json"
    out.write_text(json.dumps({"id": plan_id, "status": "waiting_approval", "plan": plan.model_dump(), "history": history}, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "plans" / f"{plan_id}.md").write_text(summary_md(plan_id, plan), encoding="utf-8")
    print(plan_id)
    return out


if __name__ == "__main__":
    import os
    main(" ".join(sys.argv[1:]), os.environ.get("REVISE_ID", "").strip(), os.environ.get("REVISE_NOTE", "").strip())

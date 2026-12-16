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


class Scene(BaseModel):
    seconds: str = Field(description="구간, 예: 0-5")
    action_ko: str = Field(description="장면 설명 (한국어)")
    video_prompt_en: str = Field(description="영상 생성용 영어 묘사. 캐릭터 이름과 행동, 배경. 글자 금지.")


class Metadata(BaseModel):
    title: str
    description: str
    hashtags: list[str]


class SongPlan(BaseModel):
    topic: str
    lesson_ko: str = Field(description="이번 편에서 아이가 배우는 한 가지 (인성 또는 생활 습관)")
    chorus_ko: str = Field(description="후렴. 4~6단어, 의성어 1개 포함")
    chorus_en: str
    hand_gestures: list[str] = Field(description="따라 할 손동작 1~2개")
    lyrics_ko: str = Field(description="전체 가사 (1절, 후렴, 2절, 후렴)")
    lyrics_en: str = Field(description="영어 자막용 번역")
    music_prompt_en: str = Field(description="음악 생성용 영어 프롬프트. 템포, 악기, 분위기. 기존 곡 언급 금지.")
    characters: list[str] = Field(description="등장 캐릭터 이름")
    scenes_long: list[Scene] = Field(description="16:9 롱폼 장면 목록 (약 2분30초~3분)")
    shorts_hook_seconds: str = Field(description="쇼츠 9:16로 잘라 쓸 구간, 예: 20-50")
    metadata_ko: Metadata
    metadata_en: Metadata
    safety_check: str = Field(description="유사성/안전 점검 결과 한 줄")


def load_config() -> dict:
    with open(ROOT / "config/channel.toml", "rb") as f:
        return tomllib.load(f)


def system_prompt() -> str:
    bible = (ROOT / "docs/world-bible.md").read_text(encoding="utf-8")
    return (
        "당신은 유아 동요 애니메이션 채널의 작가이자 작곡 기획자입니다. "
        "아래 세계관 문서를 반드시 따르고, 기존 동요·만화의 멜로디, 가사, 캐릭터를 쓰지 마세요. "
        "사실 정보는 정확해야 하며, 무섭거나 위험한 행동을 따라 하게 만드는 내용은 넣지 않습니다.\n\n"
        + bible
    )


def make_plan(topic: str, cfg: dict, previous: dict | None = None, note: str = "") -> SongPlan:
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
        output_format=SongPlan,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": cfg["plan"]["effort"]},
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"기획안 생성 실패 (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def summary_md(plan_id: str, p: SongPlan) -> str:
    return (
        f"🐘 새 기획안: {p.topic}\nID: {plan_id}\n\n"
        f"배울 점: {p.lesson_ko}\n후렴: {p.chorus_ko} / {p.chorus_en}\n"
        f"손동작: {', '.join(p.hand_gestures)}\n등장: {', '.join(p.characters)}\n\n"
        f"가사\n{p.lyrics_ko}\n\n제목: {p.metadata_ko.title}\n점검: {p.safety_check}\n\n"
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

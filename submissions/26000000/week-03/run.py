"""Contract Net runner — 실행 한 번 = 로그 파일 하나 + results.csv 한 줄.

사용법 (week-03 폴더에서, direnv 가 venv·OpenRouter 설정을 켠 상태):
  uv run python run.py baseline --dry-run              가짜 모델, 화면만 (API 호출 0)
  uv run python run.py baseline --no-save --limit 1    실제 모델, 화면만 (태스크 1개 = 호출 3번)
  uv run python run.py baseline --runs 3               공식 실행 — results.csv·logs/ 에 기록
  uv run python run.py baseline --provider anthropic   provider 선택 (openai[기본, OpenRouter] | anthropic | grok)
  uv run python run.py baseline --provider grok --model <이름>   모델까지 직접 지정

공식 9회는 한 모델로만 돌려요 (README: same model). results.csv 에 다른 모델로 돌린 행이 있으면
공식 실행을 막아요. 다른 모델은 --no-save 로 시험하세요.

무료 모델은 하루 50회까지라 공식 실행 1회(태스크 6개 × 3명 = 18회)를 하루 2회 정도 돌릴 수 있어요.
공식 기록은 고치거나 지우지 않아요. 중단된 실행도 숫자를 비우고 note 에 이유를 남겨요.
"""
import argparse
import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import llm
from contract_net import Condition, Manager, Skill, Task, make_contractors
from llm import Meter, Reply

HERE = Path(__file__).parent
TASKS_PATH = HERE / "tasks.json"
RESULTS_PATH = HERE / "results.csv"
LOGS_DIR = HERE / "logs"
HEADER = ["run", "condition", "tasks", "correct", "messages", "unassigned", "misawards", "note"]
KST = timezone(timedelta(hours=9))


# ---------------------------------------------------------------- tasks·채점


# 경로 기본값은 None 으로 두고 호출할 때 모듈 상수를 읽어요.
# `path=RESULTS_PATH` 처럼 쓰면 정의 시점 값에 고정돼, 테스트에서 경로를 바꿔도 공식 파일에 써져요.


def load_tasks(path: Path | None = None) -> tuple[list[Task], dict[int, str]]:
    """tasks.json → (gold 없는 Task 목록, {id: gold}). gold 는 채점에만 넘겨요."""
    raw = json.loads((path or TASKS_PATH).read_text(encoding="utf-8"))
    tasks = [Task(t["id"], t["desc"]) for t in raw]
    gold = {t["id"]: t["gold"] for t in raw}
    return tasks, gold


def score(awards: dict[int, str | None], gold: dict[int, str]) -> dict[str, int]:
    correct = sum(1 for tid, who in awards.items() if who == gold[tid])
    unassigned = sum(1 for who in awards.values() if who is None)
    misawards = sum(1 for tid, who in awards.items() if who is not None and who != gold[tid])
    return {"correct": correct, "unassigned": unassigned, "misawards": misawards}


# ---------------------------------------------------------------- 가짜 contractor (--dry-run)

_KEYWORDS = {
    Skill.ARITHMETIC: ("compute", "cost", "how much", "*"),
    Skill.WRITING: ("email", "description", "apology"),
    Skill.CODE: ("python", "sql", "function", "query"),
}


class FakeContractor:
    """API 없이 흐름만 보는 가짜. 공고문 키워드가 skill 과 맞으면 90, 아니면 무입찰.
    GENERAL(homogeneous)·과신 문장(overconfident)이면 늘 95 로 입찰해요."""

    def __init__(self, real):
        self.name, self.skill, self.extra = real.name, real.skill, real.extra

    def bid(self, announcement: str, meter: Meter) -> Reply:
        meter.add(0, 0)
        text = announcement.lower()
        if self.extra or self.skill is Skill.GENERAL:
            out = {"bid": True, "confidence": 95, "reason": "fake: always"}
        elif any(k in text for k in _KEYWORDS[self.skill]):
            out = {"bid": True, "confidence": 90, "reason": f"fake: matches {self.skill}"}
        else:
            out = {"bid": False, "confidence": 0, "reason": "fake: not my skill"}
        return Reply(json.dumps(out), "stop")


# ---------------------------------------------------------------- 실행 한 번


def next_run_number(path: Path | None = None) -> int:
    """results.csv 의 run 열 최댓값 + 1. 파일이 없거나 비어 있으면 1."""
    path = path or RESULTS_PATH
    if not path.is_file():
        return 1
    with path.open(encoding="utf-8", newline="") as f:
        # DictReader 는 헤더를 열 이름으로 쓰고 데이터 행만 돌려줘요. 중단된 실행도 run 은 채워져 있어요.
        runs = [int(r["run"]) for r in csv.DictReader(f) if (r.get("run") or "").strip()]
    return max(runs, default=0) + 1


def append_result(row: list, path: Path | None = None) -> None:
    path = path or RESULTS_PATH
    new = not path.is_file()
    with path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)            # note 에 쉼표가 있어도 열 수가 8개로 유지돼요
        if new:
            w.writerow(HEADER)
        w.writerow(row)


def model_tag() -> str:
    return f"{llm.PROVIDER}/{llm.MODEL}"


def recorded_models(path: Path | None = None) -> set[str]:
    """results.csv note 의 model=... 값들. 공식 실행이 한 모델로만 쌓이는지 확인용."""
    path = path or RESULTS_PATH
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8", newline="") as f:
        notes = [r.get("note") or "" for r in csv.DictReader(f)]
    return {w.split("=", 1)[1] for n in notes for w in n.split() if w.startswith("model=")}


def run_once(condition: Condition, run_no: int, tasks: list[Task], gold: dict[int, str],
             *, fake: bool = False, save: bool = True) -> list:
    """실행 한 번. 결과 행을 돌려주고, save 면 로그 파일과 results.csv 에 남겨요."""
    log_file = None
    if save:
        LOGS_DIR.mkdir(exist_ok=True)
        log_file = (LOGS_DIR / f"run-{run_no:02d}-{condition}.txt").open("w", encoding="utf-8")

    def log(line: str) -> None:
        print(line)
        if log_file:
            log_file.write(line + "\n")
            log_file.flush()

    try:
        # 첫 줄: provider·모델·temperature (강의 노트 요구). 키·URL 은 넣지 않아요.
        log(llm.describe() if not fake else "provider=fake model=keyword-rules temperature=n/a")
        log(f"run={run_no} condition={condition} tasks={len(tasks)} "
            f"started={datetime.now(KST).isoformat(timespec='seconds')}")

        team = make_contractors(condition)
        if fake:
            team = [FakeContractor(c) for c in team]
        for c in team:
            log(f"[contractor] {c.name} skill={c.skill!s} extra={c.extra!r}")

        meter = Meter()
        try:
            result = Manager(team, meter, log).run(run_no, tasks)
        except Exception as e:                      # API 최종 실패 등 → 중단된 실행
            err = f"crashed: {type(e).__name__}: {str(e)[:200]}".replace("\n", " ")
            log(f"[crash] {err}")
            row = [run_no, str(condition), len(tasks), "", "", "", "", f"model={model_tag()} {err}"]
        else:
            s = score(result.awards, gold)
            for t in tasks:                         # gold 는 채점 뒤 로그에만 나와요
                who = result.awards[t.id]
                mark = "ok" if who == gold[t.id] else ("unassigned" if who is None else "MISAWARD")
                log(f"[score] task {t.id}: award={who} gold={gold[t.id]} {mark}")
            note = (f"model={model_tag()} "
                    f"parse_fails={result.parse_fails} api_retries={meter.api_errors} "
                    f"model_calls={meter.iters} tokens={meter.tokens}")
            row = [run_no, str(condition), len(tasks), s["correct"], result.messages,
                   s["unassigned"], s["misawards"], note]
        log("[result] " + ",".join(str(v) for v in row))
    finally:
        if log_file:
            log_file.close()

    if save:
        append_result(row)
    return row


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Contract Net 실행")
    p.add_argument("condition", choices=[c.value for c in Condition])
    p.add_argument("--runs", type=int, default=1, help="연속 실행 횟수 (기본 1)")
    p.add_argument("--dry-run", action="store_true", help="가짜 모델, 기록 안 함 (API 호출 0)")
    p.add_argument("--no-save", action="store_true", help="실제 모델, 기록 안 함")
    p.add_argument("--limit", type=int, help="앞에서부터 태스크 N개만 (--dry-run·--no-save 에서만)")
    p.add_argument("--provider", choices=list(llm.PROVIDERS), default="openai",
                   help="openai(기본, OpenRouter) | anthropic | grok")
    p.add_argument("--model", help="모델 이름 직접 지정 (없으면 provider 기본 모델)")
    args = p.parse_args(argv)

    llm.configure(args.provider, args.model)     # provider 와 모델을 같이 바꿔요

    save = not (args.dry_run or args.no_save)
    if args.limit and save:
        p.error("--limit 은 테스트용이에요. 공식 실행은 태스크 전체로 돌려요 (--no-save 를 같이 주세요)")
    if save:
        others = recorded_models() - {model_tag()}
        if others:
            p.error(f"results.csv 에 다른 모델 기록이 있어요 {sorted(others)}. 공식 9회는 한 모델로만 — "
                    f"지금 모델({model_tag()})은 --no-save 로 시험하세요")

    tasks, gold = load_tasks()
    if args.limit:
        tasks = tasks[:args.limit]
    condition = Condition(args.condition)

    for i in range(args.runs):
        run_no = next_run_number() if save else 0
        if i:
            print()
        run_once(condition, run_no, tasks, gold, fake=args.dry_run, save=save)
    return 0


if __name__ == "__main__":
    sys.exit(main())

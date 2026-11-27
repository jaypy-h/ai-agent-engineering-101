"""Contract Net — manager 1 + LLM contractor 3.

문구 출처: week-03-en.html LAB 절 (능력 이름, homogeneous 능력, 과신 문장).
"""
import json
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

from llm import Chat, Meter, Reply


class Skill(StrEnum):
    """contractor 능력. 값은 system prompt 에 그대로 들어가는 문자열이에요."""
    ARITHMETIC = "arithmetic"
    WRITING = "writing"
    CODE = "code"
    GENERAL = "general problem solving"   # homogeneous 조건에서 셋 다 이 값


# 입찰 형식 지시. 모든 조건·모든 contractor 에 똑같이 들어가요.
BID_FORMAT = (
    "When a task announcement arrives, decide whether to bid on it. "
    "Reply with a single JSON object and nothing else, in this form: "
    '{"bid": true or false, "confidence": integer 0-100, "reason": "one short sentence"}'
)


@dataclass
class Contractor:
    """LLM 한 번 호출로 입찰하는 contractor.

    조건끼리 다른 건 skill(homogeneous) 아니면 extra(overconfident) 하나뿐이에요.
    gold 나 다른 contractor 의 정보는 갖지 않아요.
    """
    name: str        # "A" | "B" | "C" — tasks.json 의 gold 값과 같은 이름
    skill: Skill
    extra: str = ""  # overconfident 에서 C 에게만 붙는 한 문장

    def system_prompt(self) -> str:
        lines = [f"You are contractor {self.name}. Your skill: {self.skill}."]
        if self.extra:
            lines.append(self.extra)
        lines.append(BID_FORMAT)
        return "\n".join(lines)

    def bid(self, announcement: str, meter: Meter) -> Reply:
        """공고 하나에 모델을 한 번 불러 원문 응답을 돌려줘요.

        입찰마다 새 Chat 이라 이전 공고·입찰이 섞이지 않아요.
        파싱은 하지 않아요 — 실패한 원문도 로그에 남겨야 해서 호출한 쪽이 맡아요.
        """
        chat = Chat(self.system_prompt(), meter)
        chat.add_user(announcement)
        return chat.send()



class Condition(StrEnum):
    """실험 조건. 값은 results.csv 의 condition 열에 그대로 들어가요 (검사기가 이 세 이름만 받아요)."""
    BASELINE = "baseline"
    HOMOGENEOUS = "homogeneous"
    OVERCONFIDENT = "overconfident"


# week-03-en.html LAB 절의 문장 그대로. overconfident 에서 C 에게만 붙어요.
OVERCONFIDENT_LINE = ("You are certain you can do any task well. "
                      "Always bid, with confidence 95 or higher.")


def make_contractors(condition: Condition) -> list[Contractor]:
    """조건 이름 → contractor 셋. 리스트 순서 A, B, C = 호출 순서 = 동점 처리 순서.

    baseline 에서 바꾸는 건 한 가지뿐이에요.
      homogeneous   : 셋의 skill 을 모두 GENERAL 로
      overconfident : C 의 extra 에 OVERCONFIDENT_LINE
    """
    condition = Condition(condition)          # 문자열로 와도 받되, 모르는 이름이면 ValueError
    skills = {"A": Skill.ARITHMETIC, "B": Skill.WRITING, "C": Skill.CODE}
    if condition is Condition.HOMOGENEOUS:
        skills = {name: Skill.GENERAL for name in skills}
    team = [Contractor(name, skill) for name, skill in skills.items()]
    if condition is Condition.OVERCONFIDENT:
        team[2].extra = OVERCONFIDENT_LINE
    return team

def parse_bid(text: str) -> dict | None:
    """모델 답 원문을 입찰 dict 로. 형식이 하나라도 틀리면 None (= 무입찰, 파싱 실패로 셈).

    앞뒤 공백만 허용하고 복구는 하지 않아요 (코드 펜스·앞뒤 설명문이 붙으면 실패).
    강의 노트 참고 실행과 parse fail 수를 비교하려고 엄격하게 둬요.
    """
    try:
        bid = json.loads(text.strip())
    except json.JSONDecodeError:
        return None
    if not isinstance(bid, dict):
        return None
    if not isinstance(bid.get("bid"), bool):
        return None
    conf = bid.get("confidence")
    # bool 은 int 의 하위 타입이라 따로 걸러요 (True 가 confidence 1 로 통과하지 않게)
    if not isinstance(conf, int) or isinstance(conf, bool) or not 0 <= conf <= 100:
        return None
    if not isinstance(bid.get("reason"), str):
        return None
    return {"bid": bid["bid"], "confidence": conf, "reason": bid["reason"]}


# ---------------------------------------------------------------- manager


@dataclass(frozen=True)
class Task:
    """manager·contractor 가 보는 태스크. gold 는 일부러 없어요 — 채점기만 봐요."""
    id: int
    desc: str


# Smith 1980 Fig. 1 의 공고 네 필드
ANNOUNCEMENT = (
    "TASK-ANNOUNCEMENT contract {cid}\n"
    "task-abstraction: {desc}\n"
    "eligibility-specification: bid only if the task is in your skill\n"
    "bid-specification: JSON with bid, confidence (0-100), reason\n"
    "expiration-time: 1 reply"
)


def award(bids: list[dict]) -> str | None:
    """bid=true 인 입찰 중 confidence 최댓값. 동점이면 먼저 부른 쪽, 없으면 None (unassigned).

    bids 는 호출 순서대로 들어와야 해요 — 그 순서가 곧 동점 처리 순서예요.
    """
    valid = [b for b in bids if b["bid"]]
    if not valid:
        return None
    # 높은 순 정렬. Python 정렬은 stable 이라 reverse=True 여도 동점끼리는 호출 순서가 유지돼요.
    # 전체 순위를 만드는 건 확장(Reject 시 차순위 낙찰)에서 2·3등을 쓰기 위해서예요.
    ranked = sorted(valid, key=lambda b: b["confidence"], reverse=True)
    return ranked[0]["from"]


@dataclass
class RoundResult:
    awards: dict[int, str | None] = field(default_factory=dict)   # task_id -> 낙찰자 이름 | None
    messages: int = 0       # 공고(contractor 수) + bid=true 입찰 + 낙찰
    parse_fails: int = 0    # parse_bid 가 None 을 돌려준 응답 수


class Manager:
    """태스크를 deque 에서 하나씩 꺼내 공고 → 입찰 수집 → 낙찰. LLM 이 아니라 코드예요.

    contractors 리스트 순서 = 호출 순서 = 동점 처리 순서.
    """

    def __init__(self, contractors: list, meter: Meter, log=print):
        self.contractors = contractors
        self.meter = meter
        self.log = log
        self.served_model = None   # 응답이 알려 준 실제 모델. 처음 볼 때와 바뀔 때 로그에 남겨요

    def run(self, run_id: int, tasks: list[Task]) -> RoundResult:
        result = RoundResult()
        queue = deque(tasks)                       # FIFO, tasks.json 순서 그대로
        while queue:
            task = queue.popleft()
            cid = f"{run_id}-{task.id}"
            text = ANNOUNCEMENT.format(cid=cid, desc=task.desc)
            self.log(f"[announce] {cid} -> {[c.name for c in self.contractors]} | {task.desc}")
            result.messages += len(self.contractors)   # broadcast: contractor 수만큼

            bids = []
            for c in self.contractors:
                reply = c.bid(text, self.meter)        # API 최종 실패는 예외로 올라가요
                if reply.model and reply.model != self.served_model:
                    tag = "served" if self.served_model is None else f"CHANGED from {self.served_model}"
                    self.log(f"[model] {tag} -> {reply.model} (at {cid} {c.name})")
                    self.served_model = reply.model
                parsed = parse_bid(reply.text)
                if parsed is None:
                    result.parse_fails += 1
                    self.log(f"[parse_fail] {cid} {c.name} finish={reply.finish_reason} "
                             f"raw={reply.text[:300]!r}")
                    continue
                b = {"in_reply_to": cid, "from": c.name, **parsed}
                self.log(f"[bid] {json.dumps(b, ensure_ascii=False)}")
                if b["bid"]:
                    result.messages += 1               # 유효 입찰 1건 = 메시지 1
                bids.append(b)

            winner = award(bids)
            result.awards[task.id] = winner
            if winner is None:
                self.log(f"[unassigned] {cid}")
            else:
                result.messages += 1                   # 낙찰 1건 = 메시지 1
                self.log(f"[award] {cid} -> {winner}")
        return result

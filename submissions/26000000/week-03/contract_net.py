"""Contract Net — manager 1 + LLM contractor 3.

문구 출처: week-03-en.html LAB 절 (능력 이름, homogeneous 능력, 과신 문장).
"""
import json
from dataclasses import dataclass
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

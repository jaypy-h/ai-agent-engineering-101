"""모델 호출 — weeks/week-02/starter/tools_shared.py 에서 Chat·Meter 만 가져와 고친 것.

Week 2 원본에서 바꾼 점:
  - 도구 관련 코드(read_file, count_pattern, TOOL_SPECS, ToolCall, run_tools) 제거.
    Contract Net 입찰은 system prompt + user 메시지 하나면 돼요.
  - temperature 를 두 provider 경로 모두에 넘겨요 (원본은 안 넘김).
  - max_tokens 를 두 경로 모두에 넘겨요 (원본은 Anthropic 경로에만 1024 고정).
  - send() 에 재시도 추가 (무료 모델 429 대비). 재시도 횟수는 Meter.api_errors 에 세요.
  - describe() — 로그 첫 줄에 쓸 provider·모델·temperature 문자열.
  - Reply.finish_reason — 응답이 max_tokens 에 잘렸는지 보려고 추가.
  - Reply.model — 실제로 처리한 모델 이름 (OpenRouter 는 요청 이름과 다를 수 있어요).

provider 선택은 원본과 같아요 (import 할 때 환경 변수로 정해짐):
  ANTHROPIC_API_KEY 있음 -> Anthropic SDK
  없음                   -> OpenAI 호환 (OPENAI_API_KEY, OPENAI_BASE_URL)
  AGENT_MODEL            -> 모델 이름 (없으면 기본값을 쓰고 경고)
  AGENT_TEMPERATURE      -> 기본 0 (강의 노트 참고 실행과 같음)
  AGENT_MAX_TOKENS       -> 기본 1024 (원본 Anthropic 경로 값)
"""
import os
import sys
import time
from dataclasses import dataclass

# ---------------------------------------------------------------- meter


class Meter:
    """모델 호출 횟수·토큰. 과제의 messages(공고+입찰+낙찰)와는 다른 값이에요."""

    def __init__(self):
        self.tokens = 0
        self.iters = 0           # 성공한 모델 호출 수
        self.api_errors = 0      # 예외가 나서 재시도한 횟수 (파싱 실패와 따로 셈)

    def add(self, input_tokens: int, output_tokens: int):
        self.tokens += int(input_tokens or 0) + int(output_tokens or 0)
        self.iters += 1


# ---------------------------------------------------------------- settings


@dataclass
class Reply:
    text: str
    finish_reason: str = ""   # "stop" 이 아니면 잘렸거나 이상한 응답 (예: "length")
    model: str = ""           # 응답이 알려 준 실제 처리 모델 (요청한 MODEL 과 다를 수 있음)


PROVIDER = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "openai"
_DEFAULT_MODEL = "claude-sonnet-4-5" if PROVIDER == "anthropic" else "gpt-4o-mini"
MODEL = os.environ.get("AGENT_MODEL", _DEFAULT_MODEL)
if "AGENT_MODEL" not in os.environ:
    print(f"[llm] AGENT_MODEL 이 없어 기본 모델 {MODEL} 을 써요", file=sys.stderr)

TEMPERATURE = float(os.environ.get("AGENT_TEMPERATURE", "0"))
MAX_TOKENS = int(os.environ.get("AGENT_MAX_TOKENS", "1024"))
RETRIES = 3              # 첫 시도 + 재시도 3번
BACKOFF_SEC = 5          # 5, 10, 20초


def describe() -> str:
    """로그 첫 줄용. 키·URL 같은 값은 넣지 않아요."""
    return (f"provider={PROVIDER} model={MODEL} "
            f"temperature={TEMPERATURE} max_tokens={MAX_TOKENS}")


_client = None


def _get_client():
    global _client
    if _client is None:
        if PROVIDER == "anthropic":
            import anthropic
            _client = anthropic.Anthropic()
        else:
            from openai import OpenAI
            _client = OpenAI()
    return _client


# ---------------------------------------------------------------- chat


class Chat:
    """대화 하나. 메시지를 쌓으니, 입찰을 독립으로 하려면 입찰마다 새 Chat 을 만드세요."""

    def __init__(self, system: str, meter: Meter):
        self.system = system
        self.meter = meter
        self.messages = []
        if PROVIDER == "openai":
            self.messages.append({"role": "system", "content": system})

    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": text})

    def send(self) -> Reply:
        """모델을 한 번 불러요. 예외가 나면 재시도하고, 다 실패하면 마지막 예외를 그대로 올려요."""
        for attempt in range(RETRIES + 1):
            try:
                if PROVIDER == "anthropic":
                    return self._send_anthropic()
                return self._send_openai()
            except Exception as e:
                self.meter.api_errors += 1
                if attempt == RETRIES:
                    raise
                wait = BACKOFF_SEC * 2 ** attempt
                print(f"[llm] {type(e).__name__}: {str(e)[:120]} — {wait}초 뒤 재시도",
                      file=sys.stderr)
                time.sleep(wait)

    def _send_anthropic(self) -> Reply:
        resp = _get_client().messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, temperature=TEMPERATURE,
            system=self.system, messages=self.messages)
        self.meter.add(resp.usage.input_tokens, resp.usage.output_tokens)
        self.messages.append({"role": "assistant", "content": resp.content})
        return Reply("".join(b.text for b in resp.content if b.type == "text"),
                     resp.stop_reason or "", getattr(resp, "model", "") or "")

    def _send_openai(self) -> Reply:
        resp = _get_client().chat.completions.create(
            model=MODEL, max_tokens=MAX_TOKENS, temperature=TEMPERATURE,
            messages=self.messages)
        usage = resp.usage
        self.meter.add(getattr(usage, "prompt_tokens", 0),
                       getattr(usage, "completion_tokens", 0))
        msg = resp.choices[0].message
        self.messages.append({"role": "assistant", "content": msg.content or ""})
        return Reply(msg.content or "", resp.choices[0].finish_reason or "",
                     getattr(resp, "model", "") or "")

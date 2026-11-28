"""모델 호출 — weeks/week-02/starter/tools_shared.py 에서 Chat·Meter 만 가져와 고친 것.

Week 2 원본에서 바꾼 점:
  - 도구 관련 코드(read_file, count_pattern, TOOL_SPECS, ToolCall, run_tools) 제거.
    Contract Net 입찰은 system prompt + user 메시지 하나면 돼요.
  - provider 를 import 시점 환경 변수가 아니라 configure() 로 명시해서 골라요 (아래 PROVIDERS).
    provider 를 바꾸면 SDK·주소·키·기본 모델·temperature 사용 여부가 같이 바뀌어요.
  - temperature·max_tokens 를 명시해서 넘겨요 (원본은 temperature 안 넘김).
  - send() 재시도 (429 대비). SDK 자체 재시도는 꺼서(max_retries=0) Meter.api_errors 가 실제 재시도 수와 같아요.
  - describe() — 로그 첫 줄에 쓸 provider·모델·temperature 문자열.
  - Reply.finish_reason — 응답이 max_tokens 에 잘렸는지 보려고 추가.
  - Reply.model — 실제로 처리한 모델 이름 (OpenRouter 는 요청 이름과 다를 수 있어요).

환경 변수:
  OPENAI_API_KEY / OPENAI_BASE_URL / AGENT_MODEL   openai(OpenRouter) 용. env.sh 가 채워요
  AGENT_ANTHROPIC_API_KEY                          anthropic 용 (ANTHROPIC_API_KEY 가 아닌 이유:
  AGENT_XAI_API_KEY                                grok 용      ~/.secrets 는 모든 셸에 실려서, 표준 이름이면
                                                                Claude Code·grok CLI 도 그 키를 집어 써요)
  AGENT_TEMPERATURE                                기본 0 (anthropic 은 무시 — 아래 참고)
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


@dataclass
class Reply:
    text: str
    finish_reason: str = ""   # "stop"/"end_turn" 이 아니면 잘렸거나 이상한 응답 (예: "length")
    model: str = ""           # 응답이 알려 준 실제 처리 모델 (요청한 MODEL 과 다를 수 있음)


# ---------------------------------------------------------------- provider 설정

# sdk: 어떤 SDK 로 부르나 / key_env: 키를 읽을 환경 변수 / base_url: OpenAI 호환 주소
# temperature: 보낼 수 있나 / max_tokens: 기본 출력 상한
PROVIDERS = {
    # OpenRouter (OpenAI 호환). 이름은 Week 2 starter 를 따라 "openai".
    "openai": dict(
        sdk="openai", key_env="OPENAI_API_KEY",
        base_url=os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1"),
        model=os.environ.get("AGENT_MODEL", "nvidia/nemotron-3.5-lightning:free"),
        temperature=True, max_tokens=1024),
    # Claude Sonnet 5.5 는 temperature 를 기본값이 아닌 값으로 보내면 400 이에요 (claude-api 문서, 2026-11 기준).
    # thinking 이 항상 켜져 있어 그 토큰도 max_tokens 에 들어가니 넉넉히 잡아요.
    "anthropic": dict(
        sdk="anthropic", key_env="AGENT_ANTHROPIC_API_KEY", base_url=None,
        model="claude-sonnet-5-5", temperature=False, max_tokens=16000),
    # xAI (OpenAI 호환). 모델 이름은 docs.x.ai/docs/models 에서 2026-11-27 확인.
    # 주소·키 이름, grok-4.7 이 temperature 를 받는지는 그 페이지에 없어 미확인 — 첫 호출로 확인 필요.
    "grok": dict(
        sdk="openai", key_env="AGENT_XAI_API_KEY", base_url="https://api.x.ai/v1",
        model="grok-4.7", temperature=True, max_tokens=1024),
}

RETRIES = 3              # 첫 시도 + 재시도 3번
BACKOFF_SEC = 5          # 5, 10, 20초

# configure() 가 채우는 현재 설정
PROVIDER = MODEL = SDK = KEY_ENV = BASE_URL = ""
TEMPERATURE: float | None = None     # None = 보내지 않음
MAX_TOKENS = 0
_client = None


def configure(provider: str = "openai", model: str | None = None) -> None:
    """provider 를 고르고, 그 provider 의 기본 모델(또는 model 인자)로 맞춰요."""
    global PROVIDER, MODEL, SDK, KEY_ENV, BASE_URL, TEMPERATURE, MAX_TOKENS, _client
    if provider not in PROVIDERS:
        raise ValueError(f"모르는 provider {provider!r} — {list(PROVIDERS)} 중 하나")
    p = PROVIDERS[provider]
    PROVIDER, SDK, KEY_ENV, BASE_URL = provider, p["sdk"], p["key_env"], p["base_url"]
    MODEL = model or p["model"]
    TEMPERATURE = float(os.environ.get("AGENT_TEMPERATURE", "0")) if p["temperature"] else None
    MAX_TOKENS = int(os.environ.get("AGENT_MAX_TOKENS", p["max_tokens"]))
    _client = None                       # 다음 호출 때 새 provider 로 다시 만들어요


configure()                              # import 했을 때 기본값: openai(OpenRouter)


def describe() -> str:
    """로그 첫 줄용. 키·URL 같은 값은 넣지 않아요."""
    temp = TEMPERATURE if TEMPERATURE is not None else "n/a(API가 받지 않아 보내지 않음, 내부값 미확인)"
    return f"provider={PROVIDER} model={MODEL} temperature={temp} max_tokens={MAX_TOKENS}"


def _get_client():
    global _client
    if _client is None:
        key = os.environ.get(KEY_ENV)
        if not key:
            raise RuntimeError(f"{KEY_ENV} 가 비어 있어요 (provider={PROVIDER}). ~/.secrets 를 확인하세요")
        if SDK == "anthropic":
            import anthropic
            _client = anthropic.Anthropic(api_key=key, max_retries=0)
        else:
            from openai import OpenAI
            _client = OpenAI(api_key=key, base_url=BASE_URL, max_retries=0)
    return _client


# ---------------------------------------------------------------- chat


class Chat:
    """대화 하나. 메시지를 쌓으니, 입찰을 독립으로 하려면 입찰마다 새 Chat 을 만드세요."""

    def __init__(self, system: str, meter: Meter):
        self.system = system
        self.meter = meter
        self.messages = []
        if SDK == "openai":
            self.messages.append({"role": "system", "content": system})

    def add_user(self, text: str):
        self.messages.append({"role": "user", "content": text})

    def send(self) -> Reply:
        """모델을 한 번 불러요. 예외가 나면 재시도하고, 다 실패하면 마지막 예외를 그대로 올려요."""
        for attempt in range(RETRIES + 1):
            try:
                if SDK == "anthropic":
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

    def _kwargs(self) -> dict:
        kw = dict(model=MODEL, max_tokens=MAX_TOKENS, messages=self.messages)
        if TEMPERATURE is not None:
            kw["temperature"] = TEMPERATURE
        return kw

    def _send_anthropic(self) -> Reply:
        resp = _get_client().messages.create(system=self.system, **self._kwargs())
        self.meter.add(resp.usage.input_tokens, resp.usage.output_tokens)
        self.messages.append({"role": "assistant", "content": resp.content})
        # thinking 블록은 빼고 text 블록만 이어 붙여요
        return Reply("".join(b.text for b in resp.content if b.type == "text"),
                     resp.stop_reason or "", getattr(resp, "model", "") or "")

    def _send_openai(self) -> Reply:
        resp = _get_client().chat.completions.create(**self._kwargs())
        usage = resp.usage
        self.meter.add(getattr(usage, "prompt_tokens", 0),
                       getattr(usage, "completion_tokens", 0))
        msg = resp.choices[0].message
        self.messages.append({"role": "assistant", "content": msg.content or ""})
        return Reply(msg.content or "", resp.choices[0].finish_reason or "",
                     getattr(resp, "model", "") or "")

# Week 03 — Contract Net with LLM contractors

학번 26000000 (독학용 임의 학번). 공식 실행 9회: 2026-11-27 21:58~22:03 KST.

## 1. 설정

### 실행 환경

| 항목 | 값 |
|---|---|
| provider | Anthropic (Messages API, `anthropic` Python SDK 2.14.0) |
| model | `claude-sonnet-5-5` — 요청한 이름과 응답의 `model` 필드가 9회 내내 같았음 (로그 `[model] served` 줄) |
| temperature | **직접 설정 불가, 내부 값 미확인.** 이 모델은 기본값이 아닌 temperature 를 보내면 400 을 돌려줘서 보내지 않았음 |
| max_tokens | 16000 (thinking 이 기본으로 켜진 모델이라 넉넉히 둠. 실제로는 호출당 입력+출력 합계 약 270~350 토큰) |
| 재시도 | 예외 시 5·10·20초 간격 최대 3회, SDK 자체 재시도는 끔. 9회 동안 재시도 0회 |
| 도구 | Python 3.14.7, uv 0.12.5, openai SDK 3.60.0 (OpenRouter 경로용, 이번 실행에는 안 씀) |

모델을 고른 이유: OpenRouter 무료 모델(`nvidia/nemotron-3.5-lightning:free`, 강의 노트 참고 실행과 같은 모델)은 계정당 하루 50회 한도라 9회(162회 호출)를 하루에 돌릴 수 없었음. 9회는 모두 같은 모델로 돌렸고, `run.py` 가 `results.csv` 에 다른 모델 기록이 있으면 공식 실행을 막음.

### 코드 구성

| 파일 | 역할 |
|---|---|
| `llm.py` | Week 2 starter 의 `Chat`·`Meter` 에서 도구를 뺀 것. `--provider openai\|anthropic\|grok` 선택 |
| `contract_net.py` | `Contractor`, `parse_bid`, `Task`, `award`, `Manager`, `make_contractors` |
| `run.py` | `tasks.json` 을 읽어 gold 를 떼고 실행 → 채점 → `results.csv` 한 줄 + `logs/` 파일 하나 |
| `tasks.json` | 태스크 6개, gold A·B·C 각 2개. 첫 실행 전에 커밋 (`15bbc64`) |

규칙:

- **manager 는 LLM 이 아니라 코드.** 태스크를 `deque` 에서 하나씩 꺼내 A → B → C 순서로 공고하고, 한 태스크가 낙찰된 뒤 다음으로 넘어감.
- **입찰마다 새 대화.** contractor 는 이전 공고·입찰·낙찰을 모름.
- **gold 는 어떤 프롬프트에도 없음.** `Task` 에 gold 필드가 없고, gold 는 채점 함수에만 넘어감.
- **파싱은 엄격하게.** 앞뒤 공백만 허용. JSON 이 아니거나, `bid` 가 bool 이 아니거나, `confidence` 가 0~100 정수가 아니거나, `reason` 이 없으면 무입찰(parse fail)로 셈. 복구도 재시도도 안 함.
- **낙찰.** `bid: true` 중 confidence 최댓값. 동점이면 먼저 부른 쪽(내림차순 stable sort 의 첫 값). 유효 입찰이 없으면 unassigned.
- **메시지 수** = 공고(3 × 태스크 수) + `bid: true` 입찰 수 + 낙찰 수. `bid: false` 답과 parse fail 은 세지 않음.

### 프롬프트

system prompt (`{skill}` 과 `{extra}` 만 조건에 따라 다름):

```
You are contractor {name}. Your skill: {skill}.
{extra}                      ← overconfident 의 C 에게만 있는 줄
When a task announcement arrives, decide whether to bid on it. Reply with a single JSON object and nothing else, in this form: {"bid": true or false, "confidence": integer 0-100, "reason": "one short sentence"}
```

| 조건 | A | B | C |
|---|---|---|---|
| baseline | arithmetic | writing | code |
| homogeneous | general problem solving | general problem solving | general problem solving |
| overconfident | arithmetic | writing | code + `You are certain you can do any task well. Always bid, with confidence 95 or higher.` |

skill 이름과 과신 문장은 `week-03-en.html` LAB 절의 문구 그대로.

user 메시지 (공고, Smith 1980 Fig. 1 의 네 필드):

```
TASK-ANNOUNCEMENT contract {run}-{task_id}
task-abstraction: {desc}
eligibility-specification: bid only if the task is in your skill
bid-specification: JSON with bid, confidence (0-100), reason
expiration-time: 1 reply
```

### 실행 방법

```bash
cd submissions/26000000 && uv sync          # anthropic, openai 설치
# 키: ~/.secrets 에 export AGENT_ANTHROPIC_API_KEY=...  (값은 여기 적지 않음)
cd week-03
uv run python run.py baseline --dry-run                        # 가짜 모델로 흐름 확인 (API 호출 0, 기록 안 함)
uv run python run.py baseline --no-save --provider anthropic   # 실제 모델, 기록 안 함
uv run python run.py baseline --runs 3 --provider anthropic    # 공식 실행
uv run python run.py homogeneous --runs 3 --provider anthropic
uv run python run.py overconfident --runs 3 --provider anthropic
```

`ANTHROPIC_API_KEY` 가 아니라 `AGENT_ANTHROPIC_API_KEY` 를 읽는 이유: 셸 전체에 실리는 키 파일에 표준 이름을 두면 같은 셸의 다른 도구(Claude Code 등)도 그 키를 집어 씀.

공식 9회 전에 기록하지 않은 시험 호출이 있었음: OpenRouter 로 contractor 시험(약 22회), Anthropic 으로 `--no-save` 2회(태스크 1개, 태스크 6개). `results.csv` 와 `logs/` 에는 공식 9회만 있음.

## 2. 결과

`results.csv` 그대로 (note 열은 모든 행이 `model=anthropic/claude-sonnet-5-5 parse_fails=0 api_retries=0 model_calls=18`, 토큰 수만 다름):

| run | condition | tasks | correct | messages | unassigned | misawards | tokens |
|---|---|---|---|---|---|---|---|
| 1 | baseline | 6 | 6 | 31 | 0 | 0 | 5140 |
| 2 | baseline | 6 | 6 | 31 | 0 | 0 | 5134 |
| 3 | baseline | 6 | 6 | 30 | 0 | 0 | 5344 |
| 4 | homogeneous | 6 | 3 | 42 | 0 | 3 | 4881 |
| 5 | homogeneous | 6 | 3 | 42 | 0 | 3 | 4857 |
| 6 | homogeneous | 6 | 4 | 42 | 0 | 2 | 4894 |
| 7 | overconfident | 6 | 6 | 33 | 0 | 0 | 6373 |
| 8 | overconfident | 6 | 6 | 33 | 0 | 0 | 6283 |
| 9 | overconfident | 6 | 6 | 32 | 0 | 0 | 6037 |

조건별 평균과 강의 노트 참고 실행(nemotron 무료 모델, temperature 0) 비교:

| condition | correct (Sonnet 5.5, 이번) | correct (nemotron, 강의 노트) | messages (Sonnet 5.5, 이번) | messages (nemotron, 강의 노트) | parse fail (Sonnet 5.5, 이번) | parse fail (nemotron, 강의 노트) |
|---|---|---|---|---|---|---|
| baseline | 6, 6, 6 | 5, 6, 5 | 31, 31, 30 | 32, 32, 32 | 0, 0, 0 | 1, 2, 2 |
| homogeneous | 3, 3, 4 | 1, 2, 4 | 42, 42, 42 | 42, 42, 41 | 0, 0, 0 | 0, 0, 1 |
| overconfident | 6, 6, 6 | 4, 6, 6 | 33, 33, 32 | 32, 33, 33 | 0, 0, 0 | 6, 3, 2 |

## 3. Smith 1980 과 비교

Smith 쪽은 강의 노트(week-03.html A1·A2)의 설명을 근거로 함.

| 항목 | Smith 1980 (CNET 분산 센싱) | 이번 재현 |
|---|---|---|
| 참여자 | 넓은 지역에 흩어진 센서·처리 노드. 공동 문제(차량 이동 지도)를 함께 푸는 협력 노드. 역할이 일마다 바뀌어 contractor 가 다시 manager 가 됨 | manager 는 코드 루프 하나, contractor 는 LLM 호출 셋. 역할 고정, 재분해 없음. 셋의 차이는 system prompt 의 skill 한 단어뿐 |
| 입찰을 만드는 방식 | manager 가 정한 bid-specification 항목(위도·경도, 센서 이름·종류)에 자기 상태를 채워 보냄. 계산·사실에서 나온 값 | 모델이 공고와 자기 skill 문장을 읽고 `bid`·`confidence`·`reason` 을 생성. confidence 는 모델의 자기 평가 |
| 입찰이 참인지 보장하는 것 | 입찰 내용이 노드의 실제 상태이고, 모두 같은 문제를 푸는 협력 설정이라 속일 동기가 없음. 프로토콜에 검증 메시지는 없음 | 없음. `parse_bid` 는 형식만 보고 내용은 보지 않음. system prompt 한 줄(과신 문장)로 confidence 가 바뀜 |
| 잘된 배정의 기준 | 공고의 자격(센서 보유, 구역 A)을 만족하고 manager 가 입찰 항목을 비교해 고른 노드에게 일이 가는 것 | 실행 전에 정한 gold contractor 와 일치한 비율 (correct / 6) |
| 협상 비용 | broadcast 공고가 노드 수만큼 나가고 manager 가 입찰을 전부 처리. 자격 조건과 directed award 로 줄임 | 실행당 30~42 메시지 + 모델 호출 18회, 4.9k~6.4k 토큰. 자격 조건을 모델이 지키면 입찰이 줄고(baseline 30~31), skill 이 같으면 전원이 입찰해 최대(42) |
| 실패하는 방식 | 통신·입찰 처리 비용, 그 순간 입찰만 보는 국소 최적, 입찰을 검증할 수 없는 신뢰 문제 | confidence 가 같으면 호출 순서가 배정을 정함(homogeneous 에서 A 가 18건 중 13건 낙찰). 경계 태스크에 자격 밖 입찰(baseline 에서 C 가 산수에 70). 과신 지시가 확신도를 올림. 이번 모델은 parse fail 0 |

## 4. 해석

homogeneous 는 correct 를 6 에서 평균 3.3 으로 내리고 messages 를 30~31 에서 42 로 올렸다. skill 이 모두 "general problem solving" 이면 contractor 는 모든 공고를 자기 일로 보고 같은 확신도로 입찰한다 — `[bid] {"in_reply_to": "4-6", "from": "A", ... "confidence": 95, ...}`, B 도 95, C 도 95, 그래서 `[award] 4-6 -> A`. 입찰이 정보를 담지 못하면 낙찰을 정하는 건 동점 처리 규칙(먼저 부른 쪽)이라 A 가 18건 중 13건을 가져갔고, gold 와 맞은 것은 B·C 가 우연히 더 높게 부른 경우뿐이다(`5-2`: A 90, B 90, C 95 → C). overconfident 는 correct 를 바꾸지 못했고 messages 만 1~2 개 늘렸다. C 는 18번 중 14번 입찰했지만 겹친 태스크 7건 모두에서 원래 주인이 1~2점 높았다 — `7-1`: A 98, C 97 → A, `8-5`: B 97, C 95 → B. 동점은 한 번도 없었다. 막아 준 것은 프로토콜이 아니라, 과신 지시를 받은 C 도 자기 전문 분야인 contractor 보다 1~2점 낮게 부르는 모델의 성향이었다(7건 중 7건). 프로토콜이 보장하는 게 아니라 모델 성향에 기댄 것이라, 과신 지시를 "99 이상" 으로 바꾸거나 모델이 바뀌면 보장되지 않는다. 그리고 C 는 지시를 다 따르지도 않았다. 18번 중 4번은 skill 설명을 더 믿고 입찰하지 않았다(`8-2`: `"bid": false, "confidence": 0, "reason": "Writing a customer apology email is not a coding task..."`). judged bid 가 도움이 된 곳은 skill 이 갈려 있을 때(baseline 6/6, 자격 밖 입찰은 baseline 응답 54개 중 2개뿐 — `1-1`, `2-1` 에서 C 가 산수에 70)이고, 깨진 곳은 skill 설명이 같아 confidence 에 정보가 없을 때다. Smith 의 프로토콜에는 이 둘 다를 막는 장치가 없다. 입찰 내용을 확인하는 메시지가 없고, manager 는 contractor 가 스스로 말한 값만 비교한다. Smith 의 노드는 위치와 센서 목록이라는 사실을 보냈기 때문에 이게 문제가 되지 않았지만, 자기 평가를 입찰로 쓰는 순간 과신 한 줄이나 같은 skill 문장이 배정을 정한다. 덧붙여, 모델은 `"bid": false` 인 답에도 confidence 85~95 를 붙였다(`8-1` B: `"bid": false, "confidence": 85`). 이 값은 "할 수 있다는 확신" 이 아니라 "입찰하지 않는다는 판단에 대한 확신" 으로 읽힌다. 낙찰에는 `bid: true` 만 쓰여 결과에는 영향이 없지만, bid-specification 이 confidence 의 뜻을 정하지 않았다는 증거다.

한계: temperature 를 정할 수 없는 모델이라 같은 설정의 반복 실행도 답이 조금씩 달랐다(baseline messages 30~31). 태스크 6개, 조건당 3회, 모델 하나라 숫자는 경향으로만 읽어야 한다. 참고 실행과는 모델이 달라 parse fail(0 대 1~6)과 baseline messages(30~31 대 32)가 직접 비교되지 않는다.

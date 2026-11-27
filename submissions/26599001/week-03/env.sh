# 실행 설정 — 사용법: source env.sh
# 키 값은 여기 두지 않아요. ~/.secrets 의 OPENROUTER_API_KEY 를 옮겨 쓸 뿐이에요.
export OPENAI_BASE_URL=https://openrouter.ai/api/v1
export OPENAI_API_KEY="$OPENROUTER_API_KEY"
export AGENT_MODEL=nvidia/nemotron-3.5-lightning:free
export AGENT_TEMPERATURE=0
unset ANTHROPIC_API_KEY   # 있으면 llm.py 가 Anthropic 으로 가요
[ -n "$OPENAI_API_KEY" ] || echo "env.sh: OPENROUTER_API_KEY 가 비어 있어요 (~/.secrets 확인)" >&2

# TODO — week-03

## 미완료

- [ ] **retry (확장)**: `parse_bid()` 가 None 이면 같은 contractor 를 한 번 더 불러요.
  필수 9회에는 넣지 않아요 (README: 파싱 실패는 무입찰로 세고 보고).
  조건 이름을 `baseline-retry` 처럼 따로 붙여 `results_extra.csv` 에 기록하고,
  재시도로 parse fail 이 얼마나 줄고 호출이 얼마나 느는지 비교해요.
- [ ] 무료 모델 한도 (하루 50회, 2026-11-27 `/api/v1/key` 확인) — 정식 9회 = 162회라
  여러 날에 나눌지 크레딧을 충전할지 정하기

## 완료

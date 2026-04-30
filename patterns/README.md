# 패턴 라이브러리

이 디렉토리의 각 `*.json` 파일은 `/analyze` 엔드포인트가 사용하는 에러 패턴 정의입니다. 서버 시작 시 모두 로드됩니다.

## 패턴 파일 스키마

```json
{
  "id": "고유 식별자",
  "description": "사람이 읽을 설명 (선택)",
  "match": {
    "all_of": ["문자열1", "문자열2"]
  },
  "result": {
    "pattern_type": "...",
    "confidence": 0.95,
    "suggested_fixes": ["..."],
    "similar_cases": [{"project": "...", "pattern": "...", "resolution_time": "..."}],
    "estimated_time_saved": "90 minutes"
  }
}
```

### `match` 필드

- `all_of`: 배열의 **모든** 문자열이 `error_log`에 포함되어야 매칭 성공

향후 `any_of`, `regex` 등을 추가할 예정입니다.

### `result` 필드

매칭 성공 시 `/analyze` 응답으로 그대로 반환됩니다. 스키마는 `main.py`의 `AnalysisResult` 모델과 일치해야 합니다.

## 새 패턴 추가하기

1. `patterns/<적절한_이름>.json` 파일 생성
2. 위 스키마에 맞춰 작성
3. 서버 재시작 (또는 향후 hot-reload 도입 시 자동 적용)

## 패턴 매칭 순서

현재는 파일명 알파벳 순으로 평가하며, **첫 번째로 매칭되는 패턴**의 결과를 반환합니다. 어떤 패턴도 매칭되지 않으면 기본 응답을 반환합니다.

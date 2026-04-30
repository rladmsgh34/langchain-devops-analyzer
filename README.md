# LangChain DevOps Analyzer (PoC)

> ⚠️ **현재 상태: 초기 PoC**
> 저장소 이름의 "LangChain"은 향후 도입 목표이며, 현재 코드에는 **LangChain/Redis 통합이 포함되어 있지 않습니다**.
> ChromaDB는 통합되어 있습니다 (오프라인 sentence-transformers 임베딩 사용).

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.11+-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green)](https://fastapi.tiangolo.com)

## 목적

`gwangcheon-shop` 프로젝트에서 반복적으로 발생한 Prisma v7 의존성 체인 에러를 자동으로 감지/분류하기 위한 FastAPI 기반 분석 서비스의 **개념 증명**입니다.

## 현재 구현된 것

### 분석 파이프라인 (`/analyze`)
요청을 다음 순서로 처리합니다.

1. **정확 매칭** — `patterns/*.json`의 `match.all_of` 토큰이 모두 포함되면 즉시 응답
2. **의미 매칭** — ChromaDB + sentence-transformers (`paraphrase-multilingual-MiniLM-L12-v2`)로 큐레이션 패턴 + 학습된 성공 케이스 중 가장 가까운 것을 찾음. 임계값(`PATTERN_INDEX_MAX_DISTANCE`) 안이면 응답
3. **기본 응답** — 위 둘 다 실패 시 fallback

### 패턴 라이브러리
- 외부 JSON 파일로 분리 (`patterns/*.json`) — 코드 수정 없이 패턴 추가 가능
- 현재 포함: Prisma v7 `pure-rand` 체인, `proper-lockfile → graceful-fs` 체인

### 학습 스토어
- `POST /learn-success` — 성공 케이스를 SQLite에 저장 + ChromaDB에 임베딩 추가 → 다음 분석 호출에서 의미 매칭에 활용됨
- `POST /analyze-failure` — 실패 케이스를 SQLite에 기록 (오프라인 분석용)
- `GET /learning-cases` — 저장된 케이스 조회

### 기타 엔드포인트
- `GET /health` — 헬스체크 (실제 ChromaDB 상태, 패턴/학습 케이스 수 반영)
- `GET /patterns` — 로드된 큐레이션 패턴 조회
- `POST /search` — 정확 매칭 없이 의미 검색만 호출

## 구현되지 않은 것

- ❌ LangChain agent 연동 — VM 자원 부족(가용 RAM 3.2GB)으로 보류
- ❌ Redis 캐싱
- ❌ OpenAI / Anthropic / Gemini API 호출
- ❌ Next.js / Django / Spring Boot 등 프레임워크별 분기 로직 (현재는 단순 패턴 매칭이 모든 프레임워크에 동일하게 동작)

## 빠른 시작

### Docker
```bash
git clone https://github.com/rladmsgh34/langchain-devops-analyzer.git
cd langchain-devops-analyzer
cp .env.example .env
docker-compose up -d
curl http://localhost:8000/health
```

### 로컬 개발
```bash
pip install fastapi uvicorn pydantic chromadb sentence-transformers
uvicorn main:app --reload --port 8000
```

## 주요 설정 (환경변수)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `LEARNING_DB_PATH` | `learning_cases.db` | SQLite 학습 케이스 파일 |
| `PATTERN_INDEX_DB_PATH` | (없음, 인메모리) | 설정 시 ChromaDB 영속화 |
| `PATTERN_INDEX_EMBED_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | sentence-transformers 모델 |
| `PATTERN_INDEX_MAX_DISTANCE` | `0.7` | 의미 매칭 코사인 거리 상한 |

## API 예시

### `POST /analyze`
```json
// 요청 (한국어 쿼리도 지원)
{
  "error_log": "graceful-fs 모듈을 찾을 수 없습니다",
  "framework": "nextjs",
  "project_config": {}
}

// 응답 (의미 매칭)
{
  "pattern_type": "filesystem_dependency",
  "confidence": 0.67,
  "suggested_fixes": ["..."],
  "match_method": "semantic"
}
```

응답의 `match_method`는 `"exact"` | `"semantic"` | `"none"` 중 하나입니다.

### `POST /learn-success`
```json
{
  "error_log": "Cannot find module 'something-new'",
  "framework": "nextjs",
  "fixes_applied": ["COPY --from=builder /app/node_modules/something-new ./"],
  "notes": "신규 의존성 누락 케이스"
}
```

이후 `/analyze`가 비슷한 입력을 받으면 이 케이스를 매칭에 사용합니다.

## 패턴 추가하기

`patterns/<이름>.json`을 만들고 서버를 재시작합니다. 스키마는 [patterns/README.md](patterns/README.md) 참고.

## 테스트

```bash
pip install pytest httpx
python -m pytest tests/ -v
```

## 라이선스

MIT

# LangChain DevOps Analyzer (PoC)

> ⚠️ **현재 상태: 초기 PoC**
> 이 저장소는 아키텍처 컨셉과 두 가지 하드코딩된 패턴 매칭만 구현된 초기 단계 PoC입니다.
> 저장소 이름의 "LangChain"은 향후 도입 목표이며, 현재 코드에는 LangChain/ChromaDB/Redis 통합이 **포함되어 있지 않습니다**.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.11+-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green)](https://fastapi.tiangolo.com)

## 목적

`gwangcheon-shop` 프로젝트에서 반복적으로 발생한 Prisma v7 의존성 체인 에러를 자동으로 감지/분류하기 위한 FastAPI 기반 분석 서비스의 **개념 증명**입니다.

장기 목표는 LangChain agent + ChromaDB 벡터 스토어 기반의 학습형 분석기이지만, **현재는 그 단계에 도달하지 못했습니다.**

## 현재 구현된 것

- FastAPI 서버 (`/health`, `/analyze`, `/learn-success`, `/analyze-failure`)
- `/analyze` 엔드포인트의 두 가지 하드코딩 패턴 매칭:
  - `Cannot find module 'pure-rand'` → Prisma v7 의존성 체인 응답
  - `Cannot find module 'graceful-fs'` → 파일시스템 의존성 응답
- Docker Compose 인프라 정의 (포함만 되어 있고, 코드에서 사용하지 않음)

## 구현되지 않은 것 (향후 작업)

- ❌ LangChain agent 연동 — `requirements.txt`에 의존성은 있으나 import 없음
- ❌ ChromaDB 벡터 검색 — 마찬가지로 의존성만 존재
- ❌ Redis 캐싱 — 마찬가지로 의존성만 존재
- ❌ OpenAI / Anthropic / Gemini API 호출
- ❌ `/learn-success`, `/analyze-failure` 엔드포인트의 실제 학습 로직 (현재는 입력 무시 후 정형 응답만 반환)
- ❌ Next.js / Django / Spring Boot 등 프레임워크별 분기 로직
- ❌ `README` 이전 버전에 언급되었던 `/patterns`, `/learn` 엔드포인트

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
python -m venv venv
source venv/bin/activate
pip install fastapi uvicorn pydantic  # 현재 동작에 필요한 최소 의존성
uvicorn main:app --reload --port 8000
```

> 참고: `requirements.txt`에는 LangChain, ChromaDB 등이 포함되어 있지만 현재 코드에서는 사용되지 않습니다.

## API

### `GET /health`
서버 상태 및 미통합 서비스 현황을 반환합니다.

### `POST /analyze`
**현재 동작**: `error_log` 문자열에 `pure-rand` 또는 `graceful-fs`가 포함된 경우에만 사전 정의된 응답을 반환합니다. 그 외에는 기본 응답을 반환합니다.

```json
// 요청
{
  "error_log": "Cannot find module 'pure-rand'",
  "framework": "nextjs",
  "project_config": {}
}

// 응답 (하드코딩)
{
  "pattern_type": "prisma_dependency_chain",
  "confidence": 0.95,
  "suggested_fixes": ["..."],
  "estimated_time_saved": "90 minutes"
}
```

### `POST /learn-success`, `POST /analyze-failure`
**현재 동작**: 입력 데이터를 무시하고 `{"status": "learned"}` / `{"status": "analyzed"}` 형태의 정형 응답만 반환합니다. 실제 학습 로직은 미구현 상태입니다.

## 기여

LangChain agent 연동 / ChromaDB 통합 / 추가 패턴은 이슈와 PR로 환영합니다.

## 라이선스

MIT

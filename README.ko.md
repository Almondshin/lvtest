# lvtest — 이력서 기반 개발자 레벨테스트

[English](README.md)

lvtest는 본인 이력서를 바탕으로 인터뷰합니다. Claude Code 플러그인(`/lvtest`)으로도, 다른 MCP 클라이언트에서 쓰는 MCP 서버로도 실행됩니다. 면접관처럼 **꼬리 질문**을 이어가며 역량 7개 축을 고정된 루브릭에 따라 1~5점으로 채점하고, 종합 레벨(L1 입문 ~ L5 스태프)을 알려 줍니다.

**자기 평가 도구**입니다. 지금 수준과 다음에 채울 부분을 확인하는 용도이고, 지원자 선별용으로 만든 것이 아닙니다.

```
/lvtest ~/Documents/resume.pdf
```

## 트랙

한 세션은 한 트랙만 봅니다. 트랙마다 축 7개가 따로 있습니다.

| 트랙 | 별칭 | 제공 | 축 |
|---|---|---|---|
| `backend` | `be`, `server` | 내장 (무료) | API·서비스 설계 / 데이터 모델링·DB·트랜잭션 / 동시성·성능·캐싱 / 아키텍처·트레이드오프 / 테스트·품질 / 운영·배포·관측 / 보안·인증 |
| `frontend` | `fe`, `front`, `web` | 추가 트랙 | 컴포넌트·UI 설계 / 상태 관리·데이터 페칭 / 렌더링·성능 / 아키텍처·빌드 / 테스트·품질 / 접근성·UX·호환성 / 배포·관측·보안 |
| `devops` | `ops`, `infra`, `sre` | 추가 트랙 | IaC·프로비저닝 / CI/CD·릴리스 / 컨테이너·오케스트레이션 / 관측·장애 대응 / 신뢰성·확장·용량 / 네트워크·인프라 / 보안·시크릿·컴플라이언스 |
| `data` | `de`, `dataeng`, `data-engineering` | 추가 트랙 | 데이터 모델링·웨어하우스 / 배치 파이프라인·오케스트레이션 / 스트리밍·실시간 처리 / 분산 처리·성능·비용 / 데이터 품질·테스트 / 플랫폼 운영·관측 / 거버넌스·보안 |

이 저장소에는 엔진과 backend 트랙이 들어 있습니다. 추가 트랙은 따로 배포하는 루브릭 팩입니다. [추가 트랙](#추가-트랙)을 참고하세요.

## 요구 사항

- [Claude Code](https://claude.com/claude-code)
- [uv](https://docs.astral.sh/uv/) (Python 3.11+는 uv가 관리)

## 설치

### Claude Code 플러그인

이 저장소의 플러그인 마켓플레이스에서:

```
/plugin marketplace add Almondshin/lvtest
/plugin install lvtest@lvtest
```

또는 로컬 클론에서:

```bash
git clone https://github.com/Almondshin/lvtest ~/dev/lvtest
claude --plugin-dir ~/dev/lvtest
```

### MCP 서버

같은 엔진을 로컬 MCP 서버(stdio)로도 쓸 수 있습니다. Claude 데스크톱, Claude Code, Cursor 등 MCP 클라이언트에서 동작합니다. 사용자 컴퓨터에서 실행되고, 별도 서버로 전송되는 데이터는 없습니다.

```json
{
  "mcpServers": {
    "lvtest": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Almondshin/lvtest", "lvtest-mcp"]
    }
  }
}
```

Claude Code에서는:

```bash
claude mcp add lvtest -- uvx --from git+https://github.com/Almondshin/lvtest lvtest-mcp
```

uvx가 이 저장소에서 서버를 바로 받아 실행하므로 따로 설치할 것이 없습니다.

그다음 평소 말로 요청하면 됩니다. 예: "~/Documents/resume.pdf로 레벨테스트 해 줘", "이력서 없이 백엔드 레벨테스트". 클라이언트가 프롬프트 목록을 보여 주면 `lvtest` 프롬프트를 골라도 됩니다. 서버는 도구 14개(`lvtest_start`, `lvtest_next`, `lvtest_grade`, `lvtest_finish`, `lvtest_audit` 등)를 제공하고, 모델은 `lvtest_guide`가 돌려주는 절차를 따릅니다.

## 사용법

Claude Code 안에서, 플러그인으로:

```
/lvtest ~/Documents/resume.pdf            # 백엔드 (기본)
/lvtest be en ~/Documents/resume.pdf      # 영어로 진행 (한국어는 ko)
/lvtest be                                # 이력서 파일 없이: 경력을 직접 설명
/lvtest devops ~/Documents/resume.pdf     # 추가 트랙 (팩을 설치한 뒤)
/lvtest audit                             # 최근 세션의 채점 일관성 측정
```

- **이력서 형식**: pdf, docx, md, txt. 텍스트가 없는 스캔본 PDF는 지원하지 않습니다.
- **언어**: 한국어와 영어. 언어를 지정하지 않으면 사용자가 쓰는 언어를 따릅니다. 질문, 루브릭, 리포트가 모두 세션 언어로 나옵니다.
- **이력서 없이**: 경로를 생략하면 이력서 본문을 붙여 넣거나 경력을 몇 문장으로 설명해 달라고 묻고, 그 내용을 이력서 대신 씁니다.
- 인터뷰 중에는 "모르겠다", "넘어가자", "종료"라고 답할 수 있습니다.

한 세션은 15~22문항 정도이고 최대 25문항입니다. 리포트는 `~/.lvtest/reports/`에 마크다운으로 저장되고, 같은 트랙을 다시 응시하면 지난 결과와 비교합니다.

## 동작 방식

응시할 때마다 결과가 흔들리지 않게 하는 것이 설계 목표입니다. 판단이 필요한 일만 Claude가 하고, 나머지는 테스트가 붙은 결정론적 Python 코드가 합니다.

| 담당 | 하는 일 |
|---|---|
| **`lvtest` CLI** (결정론) | 이력서 텍스트 추출, 세션 상태 저장, 다음 축·깊이 선택, 채점 JSON 검증, 점수·확신도 계산, 종료 판정, 리포트 생성, 과거 비교 |
| **Claude** (`skills/lvtest/SKILL.md` 절차, MCP에서는 `lvtest_guide` 절차대로) | 이력서에서 축별 근거(훅) 추출, 질문 작성, 답변을 루브릭에 대조해 채점 JSON 작성, 총평 작성 |

한 턴은 이렇게 진행됩니다.

1. `lvtest next`가 **가장 불확실한 축**과 깊이 단계를 고르고 그 축의 루브릭 기준을 돌려줍니다.
2. Claude가 이력서를 인용한 질문을 하나 씁니다.
3. 사용자가 답합니다.
4. Claude가 답변을 기준에 대조해 채점하고 `lvtest grade`로 넘깁니다. CLI가 검증하고 계속할지 정합니다.

깊이 단계는 S1 경험 → S2 근거·대안 → S3 트레이드오프·한계 → S4 조건을 바꾼 심화입니다. 답이 단계 기준을 넘으면 같은 주제로 더 파고들고, 아니면 다른 축으로 넘어갑니다.

점수 계산:

```
축 점수   = Σ(strength × level_evidence) / Σstrength
분산      = Σ(strength × (level_evidence − 점수)²) / Σstrength
확신도    = min(1, Σstrength / 2) × (1 − min(분산, 1) / 2)
종합      = 축 점수의 평균 (동일 가중)
레벨      = floor(종합 + 0.5), 1~5로 제한
```

모든 축의 확신도가 0.7 이상이거나, 25문항에 도달하거나, 사용자가 중단하면 끝납니다.

### 채점 일관성 감사

채점은 LLM이 하는 유일한 단계라서, 얼마나 안정적인지 측정할 수 있게 했습니다. `/lvtest audit`은 끝난 세션의 답변을 원래 채점 값을 보지 않고 다시 채점하고, `lvtest audit`이 둘을 비교합니다. 레벨 일치율, 1레벨 이내 일치율, 평균 레벨 차이, 단계 통과 여부가 뒤집힌 횟수, 종합 레벨이 유지되는지를 알려 줍니다. 감사는 세션을 바꾸지 않습니다.

## 추가 트랙

트랙 하나는 루브릭 파일 두 개입니다: `<track>.yaml`(한국어)과 `en/<track>.yaml`(영어). lvtest는 내장 트랙을 플러그인에서 읽고, 그 밖의 트랙을 `~/.lvtest/rubrics/`(`$LVTEST_HOME/rubrics/`)에서 읽습니다.

```
~/.lvtest/rubrics/
├── devops.yaml
└── en/
    └── devops.yaml
```

팩을 이 폴더에 복사하면 `lvtest tracks`에 트랙이 나타나고 `/lvtest <track>`으로 응시할 수 있습니다. 다른 설정은 필요 없고, 플러그인을 업데이트해도 이 폴더는 그대로입니다. 팩이 내장 트랙을 덮어쓸 수는 없습니다.

같은 방법으로 자기만의 트랙도 만들 수 있습니다. [개발](#개발)을 참고하세요.

## 개인정보

모든 데이터는 사용자 컴퓨터에만 남습니다. 이력서 본문, 답변, 세션, 리포트는 `~/.lvtest/` 아래에 저장됩니다(`LVTEST_HOME`으로 변경 가능). lvtest 자체는 네트워크 호출을 하지 않습니다(첫 실행 때 uv가 Python 의존성을 내려받는 것은 예외). 인터뷰는 사용자의 Claude Code 세션 안에서 진행되므로, 답변은 평소 입력하는 메시지와 똑같이 Claude에 전달됩니다.

## 개발

```bash
uv sync
uv run pytest
uv run lvtest --help
uv run lvtest tracks     # 트랙별 축 목록
uv run lvtest-mcp        # MCP 서버 (stdio)
```

내장 루브릭은 `src/lvtest/rubric/<track>.yaml`(한국어, 원본)과 `src/lvtest/rubric/en/<track>.yaml`(영어)에 있습니다.

트랙을 만들려면:

1. `backend.yaml`과 영어 번역본을 복사해 축 정확히 7개로 다시 씁니다. 두 파일의 축 키는 같아야 합니다.
2. `track`을 파일 이름과 같게 적고, 짧은 이름을 `aliases`에 나열합니다.
3. 파일을 `~/.lvtest/rubrics/`(개인용·추가 트랙) 또는 `src/lvtest/rubric/`(내장 트랙)에 둡니다.

내장 트랙이 모든 언어로 로드되는지, 번역본의 구조가 같은지는 테스트가 확인합니다.

설계 문서: [`docs/how-lvtest-was-built.md`](docs/how-lvtest-was-built.md), [`docs/superpowers/specs/2026-08-24-lvtest-design.md`](docs/superpowers/specs/2026-08-24-lvtest-design.md)

## 라이선스

[MIT](LICENSE)

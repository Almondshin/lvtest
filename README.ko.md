# lvtest — 이력서 기반 개발자 레벨테스트

[English](README.md) | **한국어**

lvtest는 본인 이력서를 바탕으로 인터뷰합니다. Claude Code 플러그인(`/lvtest`)으로도, 다른 MCP 클라이언트에서 쓰는 MCP 서버로도 실행됩니다. 면접관처럼 **꼬리 질문**을 이어가며 역량 7개 축을 고정된 루브릭에 따라 1~5점으로 채점하고, 종합 레벨(L1 입문 ~ L5 스태프)을 알려 줍니다.

**자기 평가 도구**입니다. 지금 수준과 다음에 채울 부분을 확인하는 용도이고, 지원자 선별용으로 만든 것이 아닙니다.

```
/lvtest ~/Documents/resume.pdf
```

## 트랙

한 세션은 한 트랙만 봅니다. 트랙마다 축 7개가 따로 있습니다. 네 트랙 모두 한국어와 영어로 내장돼 있습니다.

| 트랙 | 별칭 | 축 |
|---|---|---|
| `backend` | `be`, `server` | API·서비스 설계 / 데이터 모델링·DB·트랜잭션 / 동시성·성능·캐싱 / 아키텍처·트레이드오프 / 테스트·품질 / 운영·배포·관측 / 보안·인증 |
| `frontend` | `fe`, `front`, `web` | 컴포넌트·UI 설계 / 상태 관리·데이터 페칭 / 렌더링·성능 / 아키텍처·빌드 / 테스트·품질 / 접근성·UX·호환성 / 배포·관측·보안 |
| `devops` | `ops`, `infra`, `sre` | IaC·프로비저닝 / CI/CD·릴리스 / 컨테이너·오케스트레이션 / 관측·장애 대응 / 신뢰성·확장·용량 / 네트워크·인프라 / 보안·시크릿·컴플라이언스 |
| `data` | `de`, `dataeng`, `data-engineering` | 데이터 모델링·웨어하우스 / 배치 파이프라인·오케스트레이션 / 스트리밍·실시간 처리 / 분산 처리·성능·비용 / 데이터 품질·테스트 / 플랫폼 운영·관측 / 거버넌스·보안 |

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

같은 엔진이 로컬 MCP 서버(stdio)로 동작합니다. Claude 데스크톱, Claude Code, Cursor 등 MCP 클라이언트에서 쓸 수 있습니다. 사용자 컴퓨터에서 실행되고, 이력서와 답변이 별도 서버로 전송되지 않습니다. [uv](https://docs.astral.sh/uv/)만 있으면 되고, `uvx`가 이 저장소에서 서버를 바로 받아 실행합니다.

**Claude Code**

```bash
claude mcp add lvtest -- uvx --from git+https://github.com/Almondshin/lvtest lvtest-mcp
```

**Claude 데스크톱, Cursor 등** — 클라이언트의 MCP 설정에 아래를 추가합니다(Claude 데스크톱은 설정 → 개발자 → 구성 편집, 저장 후 앱 재시작).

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

클라이언트가 `uvx`를 찾지 못하면 `command`에 전체 경로를 적으세요(`which uvx`로 확인).

## 사용법

### MCP로

평소 말로 요청하면 됩니다. 백엔드가 아닌 트랙이나 다른 언어를 원하면 함께 말하세요.

| 이렇게 말하면 | 실행되는 것 |
|---|---|
| "/Users/me/Documents/resume.pdf로 레벨테스트 해 줘" | 백엔드, 한국어 |
| "/Users/me/resume.pdf로 프런트엔드 레벨테스트" | 프런트엔드 |
| "데브옵스 레벨테스트 영어로, 이력서는 /Users/me/resume.pdf" | 데브옵스, 영어 |
| "데이터 엔지니어링 레벨테스트, 이력서 파일은 없어" | 데이터. 경력을 직접 설명합니다 |
| "백엔드 레벨테스트 10문항, 꼬리질문 없이, /Users/me/resume.pdf" | 짧은 세션 ([세션 길이](#세션-길이) 참고) |
| "지난 레벨테스트 채점 일관성 감사해 줘" | 채점 일관성 감사 |
| "레벨테스트 기록 보여 줘" | 지난 세션 목록 |

이력서는 전체 경로로 알려 주세요. 서버가 사용자 디스크에서 파일을 읽습니다. 클라이언트가 MCP 프롬프트 목록을 보여 주면 `lvtest` 프롬프트에 `track`, `lang`, `resume_path`, `questions`, `followups`를 넣어 시작할 수도 있습니다.

서버는 도구 14개를 제공합니다. 모델은 `lvtest_guide`에서 절차를 읽고 `lvtest_start`, `lvtest_profile`, `lvtest_next`, `lvtest_ask`, `lvtest_grade`, `lvtest_finish`로 인터뷰를 진행합니다. `lvtest_report`는 전체 리포트를 돌려주고, `lvtest_transcript`와 `lvtest_audit`은 감사에 쓰이며, `lvtest_tracks`, `lvtest_status`, `lvtest_history`, `lvtest_sessions`는 조회용입니다. 처음 쓸 때 클라이언트가 도구 사용 승인을 묻습니다.

### Claude Code 플러그인으로

```
/lvtest ~/Documents/resume.pdf            # 백엔드 (기본)
/lvtest fe ~/Documents/resume.pdf         # 프런트엔드
/lvtest devops ~/Documents/resume.pdf     # 데브옵스·인프라
/lvtest data ~/Documents/resume.pdf       # 데이터 엔지니어링
/lvtest devops en ~/Documents/resume.pdf  # 영어로 진행 (한국어는 ko)
/lvtest be                                # 이력서 파일 없이: 경력을 직접 설명
/lvtest be 10 ~/Documents/resume.pdf      # 최대 10문항
/lvtest fe 15 nofollow ~/resume.pdf       # 15문항, 꼬리 질문 없이
/lvtest audit                             # 최근 세션의 채점 일관성 측정
```

- **이력서 형식**: pdf, docx, md, txt. 텍스트가 없는 스캔본 PDF는 지원하지 않습니다.
- **언어**: 한국어와 영어. 언어를 지정하지 않으면 사용자가 쓰는 언어를 따릅니다. 질문, 루브릭, 리포트가 모두 세션 언어로 나옵니다.
- **이력서 없이**: 경로를 생략하면 이력서 본문을 붙여 넣거나 경력을 몇 문장으로 설명해 달라고 묻고, 그 내용을 이력서 대신 씁니다.
- 인터뷰 중에는 "모르겠다", "넘어가자", "종료"라고 답할 수 있습니다.

### 세션 길이

문항이 많으면 답하다 지치므로, 첫 질문 전에 두 가지를 묻습니다.

| 설정 | 선택지 | 기본값 |
|---|---|---|
| 문항 수 | 7~25 사이의 수. 예: 10, 15, 20 | 25 |
| 꼬리 질문 | 포함 / 제외 | 포함 |

- **문항 수**는 상한입니다. 모든 축의 판정이 끝나면 그 전에도 끝납니다. 상한이 작아도 7개 축은 각각 한 문항 이상 묻습니다.
- **꼬리 질문 제외**는 주제마다 한 문항만 묻는다는 뜻입니다. 같은 주제에서 "왜"와 "조건이 바뀌면"을 더 묻지 않습니다. 이 경우 최대 14문항입니다.
- 세션이 짧을수록 판정의 확신도가 낮아집니다. 리포트에 축별 확신도와 사용한 설정이 적힙니다.

"기본으로"라고 답하면 기본값으로 시작합니다. 처음부터 함께 말하면(`/lvtest be 10 nofollow …`, MCP에서는 "10문항, 꼬리질문 없이") 묻지 않습니다.

기본값으로는 한 세션이 15~22문항 정도입니다. 리포트는 `~/.lvtest/reports/`에 마크다운으로 저장되고, 같은 트랙을 다시 응시하면 지난 결과와 비교합니다.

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

깊이 단계는 S1 경험 → S2 근거·대안 → S3 트레이드오프·한계 → S4 조건을 바꾼 심화입니다. 답이 단계 기준을 넘으면 같은 주제로 더 파고들고, 아니면 다른 축으로 넘어갑니다. 꼬리 질문을 제외하면 모든 질문이 S1에 머뭅니다.

점수 계산:

```
축 점수   = Σ(strength × level_evidence) / Σstrength
분산      = Σ(strength × (level_evidence − 점수)²) / Σstrength
확신도    = min(1, Σstrength / 2) × (1 − min(분산, 1) / 2)
종합      = 축 점수의 평균 (동일 가중)
레벨      = floor(종합 + 0.5), 1~5로 제한
```

모든 축의 확신도가 0.7 이상이거나, 문항 상한(더 적게 정하지 않았다면 25)에 도달하거나, 사용자가 중단하면 끝납니다.

### 채점 일관성 감사

채점은 LLM이 하는 유일한 단계라서, 얼마나 안정적인지 측정할 수 있게 했습니다. `/lvtest audit`은 끝난 세션의 답변을 원래 채점 값을 보지 않고 다시 채점하고, `lvtest audit`이 둘을 비교합니다. 레벨 일치율, 1레벨 이내 일치율, 평균 레벨 차이, 단계 통과 여부가 뒤집힌 횟수, 종합 레벨이 유지되는지를 알려 줍니다. 감사는 세션을 바꾸지 않습니다.

## 나만의 트랙

트랙 하나는 루브릭 파일 두 개입니다: `<track>.yaml`(한국어)과 `en/<track>.yaml`(영어). lvtest는 내장 트랙 외에 `~/.lvtest/rubrics/`(`$LVTEST_HOME/rubrics/`)에 둔 트랙도 읽습니다.

```
~/.lvtest/rubrics/
├── mobile.yaml
└── en/
    └── mobile.yaml
```

그러면 `lvtest tracks`에 트랙이 나타나고 `/lvtest mobile`과 MCP에서 쓸 수 있습니다. lvtest를 업데이트해도 이 폴더는 그대로이고, 직접 만든 트랙이 내장 트랙을 덮어쓸 수는 없습니다. 파일 형식은 [개발](#개발)을 참고하세요.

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

1. `src/lvtest/rubric/`의 `backend.yaml`과 영어 번역본을 복사해 축 정확히 7개로 다시 씁니다. 두 파일의 축 키는 같아야 합니다.
2. `track`을 파일 이름과 같게 적고, 짧은 이름을 `aliases`에 나열합니다.
3. 파일을 `~/.lvtest/rubrics/`(개인용 트랙) 또는 `src/lvtest/rubric/`(내장 트랙)에 둡니다.

내장 트랙이 모든 언어로 로드되는지, 번역본의 구조가 같은지는 테스트가 확인합니다.

설계 문서: [`docs/how-lvtest-was-built.md`](docs/how-lvtest-was-built.md), [`docs/superpowers/specs/2026-08-24-lvtest-design.md`](docs/superpowers/specs/2026-08-24-lvtest-design.md)

## 라이선스

[MIT](LICENSE)

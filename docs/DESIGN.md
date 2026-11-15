# REHAB QUEST 디자인 방향

운동을 하면서 보는 경기 화면. 기존 경기장 배경 사진과 REHAB QUEST 원본 로고는 유지한다. 경기와 다음 조작이 먼저 보이고, 측정 근거는 그 옆과 아래에 둔다.

## 적용한 스킬

- [frontend-design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md): 실제 운동 도구라는 맥락에서 색·서체·배치를 정하고, 같은 카드의 반복과 불필요한 영문 라벨을 제거한다.
- [emil-design-eng](https://github.com/emilkowalski/skills/blob/main/skills/emil-design-eng/SKILL.md): 버튼에 짧은 누름 피드백을 주고, 모달과 상태 전환만 절제해 움직인다. 키보드와 동작 줄이기 설정을 지원한다.
- [web-design-guidelines](https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/SKILL.md): 레이블, 포커스, 터치 영역, 오류 안내, 숫자 정렬과 반응형을 검수한다.

참고한 글: [디자인 스킬 7종](https://note.com/horiday018/n/n0a4af0ad5aee?hl=ko), [Zima UI/UX 스킬 비교](https://shop.zimaspace.com/blogs/tech-ai-hub/10-best-ai-design-skills-tools-for-better-ui-ux).

첫 글의 minimalist-skill과 soft-skill 원본 경로는 현재 404이므로 설치·적용했다고 표시하지 않는다. 스킬은 원문을 읽고 이번 구현에 적용하며 전역 설정에 자동 설치하지 않는다.

## 기준

배색: 바탕 `#11171e`, 표면 `#1b242d`, 글자 `#f0e9dc`, 보조 글자 `#b3b8b9`, 주조작 `#d6b778`, 성공 `#91baa2`, 실패 `#e1a49b`. 경기장은 기존 사진과 따뜻한 조명·재질을 유지한다.

서체: 한국어는 Windows의 맑은 고딕, 라틴과 숫자는 Bahnschrift. 기능과 단위는 12–14px, 섹션 제목은 15–18px, 횟수만 크게 표현한다. 외부 폰트 요청은 하지 않는다.

배치:

```text
브랜드                     입력 상태   경과 시간   장치 설정
경기 화면                               훈련 패널
  단계 / 반복                           목표와 횟수
  원본 3D 팔 모델                       EMG + 자세 판정
  최소한의 경기 피드백                  두 채널 신호
  현재 판정 / 팔꿈치 각도               기록·목표 설정 / 시작·정지
신호 이력                               판정 기록
```

기존 경기장 사진과 원본 아이콘을 유지하고, 제공된 3D 팔 모델의 경기 분위기에 맞춰 어두운 패널과 절제된 금색 강조를 사용한다. 큰 마케팅 제목은 재도입하지 않는다. 하나의 주조작 버튼을 두고, 카드마다 그림자·광택·영문 표제를 반복하지 않는다. 이전에 수정한 첫 화면 내 경기 영역 전체 노출을 유지한다.

## 개편 전 점검

| Before | After | Why |
| --- | --- | --- |
| 남색 카드마다 금색·청록 발광과 영문 표제 | 어두운 훈련 패널과 역할에 따른 간격 | 신호와 조작의 구분을 실제 사용 순서에 맞춘다. |
| 경기 배경 사진 위 여러 HUD·작은 동작 그림 | 기존 경기장 배경과 3D 모델을 유지하고, 판정·각도를 정돈 | 운동 중 시선을 분산시키지 않는다. |
| 조작 버튼이 오른쪽 패널 아래로 밀림 | 핵심 조작은 첫 화면 패널 하단에 유지 | 운동 시작·일시정지를 바로 찾는다. |
| 설정 화면의 빽빽한 필드 | 연결과 보정을 두 영역으로 나눈 같은 디자인 | 초기 설정의 순서를 드러낸다. |

## Validation

Chrome checks passed at 1440x900, 1366x768, 1280x720, 1920x1080, 1024x768, 844x390, 700x900 and 390x844. The arena fits the first viewport, and desktop session controls stay visible. No horizontal page overflow was observed. Keyboard access and reduced-motion mode were checked.

32 Python tests and 4 current 3D model tests passed. Chrome also passed simulated live device connection, both calibration steps, start/pause, and switching back to recorded playback. Hardware behavior was not changed.

[Desktop preview](../tests/design-desktop.png) / [Device and calibration preview](../tests/settings-preview.png) / [Mobile preview](../tests/design-mobile.png)

브랜드 표기는 REHAB QUEST로 통일한다. 사용자 제공 `rehab-quest-logo.png`를 상단·브라우저·실행 파일 아이콘에 사용하고, 페이지 하단 푸터와 평가 문구는 표시하지 않는다.

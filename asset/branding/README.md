# REP QUEST 로고

- `rep-quest-logo-v1.png`: 투명 배경 로고 원본.
- `rep-quest-logo-v1.prompt.txt`: 생성 도구와 최종 프롬프트.
- 디자인: 맞잡은 손·근육의 아이보리 판화, 금색 배지, 청록색 신호 파형, REP QUEST 워드마크.

내장 image_gen으로 생성했습니다. 게임 상단과 브라우저 아이콘에 적용했으며 런타임 사본은 `emg_game/static/images/rep-quest-logo-v1.png`입니다. Windows 빌드에서도 자동으로 포함합니다. 기존 실행 파일은 `scripts/Build-WindowsGame.ps1`로 다시 빌드해야 반영됩니다.

## REHAB QUEST

`rehab-quest-logo.png`는 사용자가 제공한 새 원본 이미지이며, 재생성하거나 수정하지 않고 그대로 사용합니다. 상단 로고, 브라우저 아이콘, Windows 실행 파일 아이콘에 적용합니다.

## Transparent icon

`rehab-quest-logo-transparent.png` removes the exterior background with imagegen. The enclosed dark shield and banner remain opaque. The original `rehab-quest-logo.png` is preserved. The transparent variant is used in the header, favicon, and Windows executable icon.

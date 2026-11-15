# 게임 분리 기록 · 원본 유지

새 게임은 `E:\Develop\EMGGoalGame`에 복사되어 독립 실행·초기 보정·브라우저 검증을 마쳤습니다. 사용자는 **원본은 EMGtrain에 그대로 유지**하도록 결정했습니다. 이동과 삭제를 수행하지 않았으며 추가 승인은 필요하지 않습니다.

아래는 자동 승인 검토에서 거절된 과거 보관 이동 제안이며 실행하지 않습니다. 게임 복사본의 기존 문서와 이전 실행 파일은 `EMGGoalGame/docs/history/`, `EMGGoalGame/releases/legacy/`에 복사해 보존했습니다.

| EMGtrain 원본 | EMGGoalGame 보관 위치 |
|---|---|
| `emg_game/` | `legacy/source/emg_game/` |
| `asset/` | `legacy/source/asset/` |
| `reference/artec_arm/` | `legacy/source/reference/artec_arm/` |
| `build/` (`quest`, `quest_payload`만 존재) | `legacy/build/` |
| `dist/` (`quest`만 존재) | `legacy/dist/` |
| `releases/` | `releases/legacy/` |
| `results/modeling/` | `legacy/source/results/modeling/` |
| `asset_model_config.json`, `requirements-build.txt` | `legacy/source/` 아래 같은 이름 |
| `EMG_QUEST_GAME.md`, `EMG_3D_ARENA.md`, `EMG_USER_ASSET.md` | `docs/history/` 아래 같은 이름 |
| 아래 게임 스크립트 7개 | `legacy/source/scripts/` 아래 같은 이름 |
| 아래 게임 테스트 6개 | `legacy/source/tests/` 아래 같은 이름 |

스크립트: `Start-QuestGame.ps1`, `Build-QuestModel.ps1`, `Build-WindowsGame.ps1`, `quest_desktop_entry.py`, `build_windows_game.py`, `build_scanned_hand.py`, `grip_pose.py`.

테스트: `test_emg_game.py`, `test_asset_model.py`, `test_desktop_bundle.py`, `test_arm_pose.js`, `test_imported_model.js`, `test_grip_pose.py`.

`emg_pilot`과 `emg_review`의 참조 검사에서 위 에셋·빌드·배포 경로를 사용하는 학습 코드는 발견되지 않았습니다. 게임 테스트와 게임 스크립트만 기존 게임 모듈을 참조합니다.

학습 데이터·평가 결과는 EMGtrain에 유지합니다. 재생 패키지 생성은 `emg_pilot.quest_replay`, 과거 팔둘레 모델은 `emg_pilot.goal_model`에도 복사해 실행 가능한 상태입니다. 기존 게임 코드·테스트와 명령도 유지됩니다.

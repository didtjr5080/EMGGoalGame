# EMGGoalGame · REHAB QUEST

EMGtrain에서 분리한 독립 게임입니다. 게임 코드·3D 에셋·고정 재생 데이터·카메라 자세 모델을 이 폴더에서 관리합니다. 학습 데이터나 EMGtrain 가상환경 없이 실행합니다.

사용자 결정에 따라 EMGtrain의 기존 파일은 그대로 유지합니다. 이 폴더는 독립 게임 복사본이며 원본을 삭제하거나 이동하지 않았습니다.

## 실행

Windows 실행 파일은 [최신 릴리즈](https://github.com/didtjr5080/EMGGoalGame/releases/latest)에서 `REHAB_QUEST.exe`를 내려받으세요. Python 설치 없이 로컬 서버와 브라우저가 열립니다. 종료는 콘솔의 Ctrl+C입니다.

자세 인식 모델은 EXE와 같은 폴더의 `models/pose_landmarker_lite.task`를 사용합니다. EXE를 옮길 때 `models` 폴더도 함께 복사하세요. 모델은 Python에서 바이트로 읽어 MediaPipe에 전달하므로 한글 경로에서도 로딩할 수 있습니다.

**이전 게임 프로세스와 브라우저 탭을 모두 종료한 후 실행하세요.** 구버전 서버가 남아 있으면 브라우저가 이전 모델에 연결될 수 있습니다.

소스에서 처음 실행할 때:

```powershell
cd E:\Develop\EMGGoalGame
powershell -ExecutionPolicy Bypass -File .\scripts\Setup-Live.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\Start-QuestGame.ps1
```

처음에는 설치 스크립트로 전용 `.venv`와 자세 모델을 설치합니다. 설치한 뒤에는 시작 스크립트만 실행하면 됩니다. Python 3.12 권장. `Setup-Live.ps1`은 의존성과 공식 MediaPipe Pose Landmarker Lite 모델을 설치합니다. 게임을 실행할 때마다 학습·에셋 재생성·테스트를 수행하지 않습니다.

## 캠·EMG 연결과 보정

실시간 운동 화면 오른쪽의 캠 블록에서 자세 인식을 확인할 수 있습니다. 운동 중 자세 인식이 끊기면 진행 중 반복은 취소하고 대기하며, 캠이 다시 인식하고 EMG 신호가 정상이면 자동으로 이어집니다. 팔을 편 상태에서 다음 반복을 시작하세요. 직접 누른 일시정지와 EMG 단절·장치 오류에는 자동 재개하지 않습니다.

1. **장치 설정**을 열고 입력 모드를 **캠 + EMG 실시간 운동**으로 선택합니다.
2. ESP32 COM 포트, 카메라 번호(기본 0), 운동할 팔, 활성 판정 센서, 목표 횟수를 설정합니다. CH1은 이두근, CH2는 상완요골근입니다.
3. **연결하고 보정 준비**를 누릅니다. 카메라를 고정하고 선택한 팔의 어깨·팔꿈치·손목·골반이 미리보기에 보이게 앉습니다.
4. 팔을 편 상태로 힘을 빼고 **안정 보정**을 눌러 3초 유지합니다.
5. 같은 위치에서 팔을 굽혀 힘을 주고 **수축 보정**을 눌러 3초 유지합니다. 두 자세는 35도 이상 차이가 나야 하고, 선택한 EMG 채널의 envelope 차이는 30 ADC 이상이어야 합니다.
6. **설정 적용**를 누른 뒤 팔을 편 상태에서 **운동 시작**을 누릅니다.

펴기→굽히기→펴기 한 주기가 한 반복입니다. 보정한 가동 범위, 몸통 변화 15도 이하, 상완 변화 20도 이하, 0.6–12초 동작 시간과 0.2초 이상 누적 EMG 활성 기준을 모두 만족하면 유효 횟수가 올라갑니다. 초기 보정 중에는 점수를 부여하지 않습니다. 자세 추적·입력 손실은 진행 중 반복을 취소하고 게임을 멈춥니다. 장치 오류·재연결·앱 재실행 후 보정을 다시 해야 합니다.

실시간 판정은 **개인 보정 규칙**입니다. 저장된 OOF 예측의 RLS 모델을 실시간 추론으로 재사용하지 않습니다. 활성 비율은 안정→수축 신호 차이에 대한 비율이며 MVC 근활성도 백분율이 아닙니다. 단일 카메라의 2D 자세 추정은 카메라 방향과 가림에 영향을 받습니다.

## 장치 프로토콜

[EMGContloller](https://github.com/didtjr5080/EMGContloller)의 기본 프로필을 기준으로 합니다. 460800 baud, 500 Hz, 12-bit ADC, 다음 5열 ASCII CSV를 사용합니다.

```text
time_us,biceps_env,biceps_raw,brachio_env,brachio_raw
```

현재 장치의 v3 펌웨어 헤더 `time_us,biceps_env,biceps_raw,triceps_env,triceps_raw`도 지원합니다. 이 펌웨어는 CH2 전완 센서의 ENV/RAW를 호환성을 위해 `triceps`라는 이름으로 전송합니다. 실제 부착 위치가 이두근/전완인지 확인하세요. 값의 순서는 CH1 ENV/RAW, CH2 ENV/RAW로 유지합니다.

연결 시 ESP32 EN을 한 번 리셋해 부팅 헤더를 확인합니다. 위 두 형식 이외의 헤더, ADC 포화, 재시작 또는 20ms를 넘는 장치 시각 간격을 발견하면 보정을 무효화합니다.

카메라 처리는 [MediaPipe Python Pose Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker/python)를 사용합니다. 영상은 로컬 처리·미리보기만 하며 파일로 녹화하거나 외부에 전송하지 않습니다. 게임 설정만 `settings.json`에 저장하며 보정값은 세션 메모리에 둡니다. CSV 저장으로 반복별 판정·RMS를 내보낼 수 있습니다.

## 구조와 학습 경계

- `emg_game/`: 서버, 실시간 장치 처리, 게임 화면.
- `bundled_replay/`: 해시를 검증하는 기존 테스트 예측 158회.
- `asset/`: 기존 수정·브랜딩을 보존한 원본 에셋.
- `models/`: 공식 자세 추적 모델.
- `scripts/`: 설치·실행·Windows 빌드 및 에셋 도구.
- `docs/history/`: 분리 전 게임·모델 문서. 과거 명령과 경로는 역사 자료입니다.
- 실행 파일은 Git 이력에 포함하지 않고 GitHub Releases에서 배포합니다. 로컬 구버전과 원본 압축 파일은 삭제하지 않고 Git 대상에서만 제외합니다.

EMGtrain에는 학습·평가와 내보내기 도구를 유지합니다.

```powershell
cd E:\Develop\EMGtrain
.\.venv\Scripts\python.exe -m emg_pilot.quest_replay --config emg_game_config.json
```

새 패키지의 `manifest.json`, `replay.json`을 게임의 `bundled_replay/`로 함께 복사합니다. 연구용 팔둘레 모델은 `emg_pilot.goal_model`로 이동했으며 게임 판정에는 연결하지 않습니다.

## 검증과 빌드

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/test_imported_model.js
# 선택: pip install playwright 후 로컬 Chrome으로 UI 검증
.\.venv\Scripts\python.exe tests/browser_smoke.py
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\scripts\Build-WindowsGame.ps1
```

`tests/test_arm_pose.js`의 구형 스캔 손 fixture는 기존 `palm-wrap-v2`이고 검사 코드는 v3를 기대하여 2건이 실패합니다. 현재 게임은 사용자 OBJ 모델을 사용합니다. 이 과거 스캔 자료는 변경하지 않았습니다.

이 환경에서 공식 자세 모델 로드는 검증했습니다. COM 목록에는 기본 통신 포트와 Bluetooth 포트만 있었으며 USB ESP32는 발견되지 않았습니다. 카메라 0도 열리지 않았습니다. 실제 센서·착용 자세로 보정 및 운동 판정 확인은 장치를 연결한 뒤 진행해야 합니다.

## Interface design

The current training interface preserves the original arena background and REHAB QUEST crest, with dark training panels and restrained gold accents. See [design decisions and skill references](docs/DESIGN.md). Close old game processes and launch the executable downloaded from the latest GitHub release.

## Research Ridge/RLS

The default live score remains the existing rules. Device settings include research-only shadow comparison, reviewer-labelled calibration, frozen RLS, AI scoring, and session export. See [usage](docs/LIVE_AI_GUIDE.md), [feature/model contract](docs/LIVE_AI_CONTRACT.md), and [implementation and verification report](docs/LIVE_AI_WORK_REPORT.md). Independent real-device AI validation is pending.

> 현재 기본 화면은 **사용자가 추가한 OBJ 양팔·맞잡기 모델(v14)**입니다. 실행·구조는 [EMG_USER_ASSET.md](EMG_USER_ASSET.md)를 참고하세요. 아래 스캔 제작 내용은 이전 구현 기록이며 기본 시작 경로에서 사용하지 않습니다.

# REP QUEST — 맞잡기 손 모델 v13

현재 코드는 [외부 Blender 모델링 스킬](.agents/skills/blender-modeling/SKILL.md)을 적용해 Artec 손 스캔을 쥔 자세로 변형하는 방식입니다. **변환 스크립트와 게임 연결을 작성한 상태이며, Blender 모델 생성·렌더·테스트·게임 실행은 수행하지 않았습니다.** 아래 명령으로 메시를 생성해야 새 게임이 시작됩니다.

## 처음 한 번 모델 생성

Blender 4.2 이상이 필요합니다. 설치되어 있지 않으면 실행합니다.

```powershell
winget install --id BlenderFoundation.Blender --exact
```

그다음 새 PowerShell에서 실행합니다.

```powershell
Set-Location 'E:\Develop\EMGtrain'
powershell -NoProfile -ExecutionPolicy Bypass -File '.\scripts\Build-QuestModel.ps1'
```

자동으로 경로를 찾지 못하면 `-BlenderPath 'C:\실제경로\blender.exe'`를 추가합니다. 빌드는 Blender의 별도 초기 장면에서 수행하며 열어 둔 장면을 조작하지 않습니다.

- 원본: `reference/artec_arm/arm_stl.zip` — SHA-256을 확인하고 그대로 보존.
- 새 메시: `emg_game/static/models/scanned_grip.json` — 스캔 손목 절단, 손가락 관절 변형, 삼각형 수 조정. 자세 표식은 `palm-wrap-v3`.
- 검토 이미지: `results/modeling/scanned_grip/hand_front.png`, `hand_back.png`, `clasp.png`, `clasp_side.png`, `clasp_top.png`.
- Blender 파일: `results/modeling/scanned_grip/scanned_grip.blend` — 숨긴 `GEO-editable-scan-*`와 `RIG-grip-*`로 손가락 자세 수정 가능. 화면에 보이는 메시는 변형을 적용한 사본.

손 관절 좌표는 이 스캔에 맞춘 초기 추정치이며, `clasp.png`에서 엄지·손가락 접촉을 확인해야 합니다. 검토 렌더는 형태 확인용 기본 재질이고, 게임에서는 기존 아이보리 판화 셰이더를 적용합니다. 충돌을 자동으로 해결하는 물리 모델은 없습니다.

## 게임 실행

기존 서버를 Ctrl+C로 종료한 뒤 실행합니다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'E:\Develop\EMGtrain\scripts\Start-QuestGame.ps1' -Port 8767
```

http://127.0.0.1:8767 에서 Ctrl+F5로 새로고침합니다. 시작 스크립트가 생성 메시와 관절·게임 검증을 실행합니다. 새 메시가 없거나 손상되면 중단하고 기존 도형 손으로 대체하지 않습니다. 학습이나 정확도 재계산은 수행하지 않으며 기존 RLS AND 판정 기록을 재생합니다.

손에 비해 팔이 과장돼 보이던 비율도 조정했습니다. 팔의 굵기와 어깨 간격을 줄이고 손목 위치·카메라를 변경했습니다. 팔은 계속 코드 생성 SkinnedMesh이며 손만 실제 스캔 기반입니다.

## 구현과 검증

- `scripts/build_scanned_hand.py`: Blender에서 원본 스캔을 읽고 메시·관절·쥔 자세를 구성, 미리보기 렌더 후 게임용 JSON 출력. 생성 실패 시 기존 JSON 보존.
- `scripts/Build-QuestModel.ps1`: 로컬 Blender 경로 검색과 별도 장면 빌드. `--python-exit-code 1`로 실패 전파.
- `emg_game/static/arm_model.mjs`: 연속 팔 SkinnedMesh와 관절 계산. 손은 BufferGeometryLoader로 스캔 메시를 읽음.
- `emg_game/static/arena3d.mjs`: 기존 아레나 사진, 아이보리 판화 재질, 진행·반복 애니메이션과 스캔 손 연결.
- `tests/test_arm_pose.js`: 길이·손목 정렬, 스캔 메시의 정점·인덱스·메타데이터 검증. 모델 생성 후 실행 필요.
- `tests/test_emg_game.py`: 정적 파일 경로·MIME·로컬 조작 권한과 AND 집계 검증.

문법 검사만 수행했습니다. 테스트·Blender 빌드·실제 WebGL 화면은 미검증입니다. 장면의 자연스러움과 GPU 성능은 재생 화면에서 확인해야 합니다.

## 외부 자료와 도구

- 스킬: [RobLe3/cc-blender-skill](https://github.com/RobLe3/cc-blender-skill), MIT. 프로젝트의 `.agents/skills/`에 설치했습니다. 커밋·라이선스는 `blender-source.json`, `BLENDER-LICENSE.txt`에 보관합니다. 다음 턴부터 설치된 스킬로 사용할 수 있습니다.
- 손 스캔: [Artec 3D — Arm](https://www.artec3d.com/ko/3d-models/arm), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 변형 사항과 출처를 게임 하단에도 표시합니다.
- Three.js: 로컬 r187, MIT. `static/vendor/THREE-LICENSE.txt`와 `three-source.json`에 보관합니다. 외부 CDN 연결은 필요하지 않습니다.
- fal: 3D 생성을 위한 연결 후보로 제안했습니다. 설치·연결은 확인되지 않았으며 이 구현에서는 호출하지 않았습니다.
- Blender MCP 서버도 연결되어 있지 않습니다. 위 명령이 로컬 Blender Python을 실행합니다.

## 로컬 실행과 아두이노

현재 게임은 로컬 Python 서버와 브라우저 화면으로 저장 기록을 재생합니다. 아두이노 USB 시리얼 수집 및 실시간 추론은 아직 연결하지 않았습니다. 향후 아두이노 → 로컬 Python의 전처리·개인화 모델 → 반복 판정 이벤트 → 게임 화면 순서로 연결합니다.

## v12 맞잡기 수정

원본 스캔의 손가락 대응은 축별 투영으로 재확인해 유지했습니다. 각 손을 따로 말던 고정 각도와 한 손을 6mm 아래로 옮기던 처리를 제거했습니다. 네 손가락은 상대 손등의 표면을 향해 감싸고, 엄지는 상대 검지 기저부 위를 덮도록 두 손의 공통 좌표계에서 관절을 계산합니다. 손목 위치도 손바닥이 가까워지도록 조정했으며, 이동 중 손목이 별도로 꺾이는 동작은 추가하지 않았습니다.

관절 길이는 유지하고, 접촉 목표에 닿지 않는 오차가 15mm를 초과하면 제작을 중단합니다. 이는 관절 목표에 대한 검사이며 실제 피부 메시의 충돌·관통을 검증하는 것은 아닙니다. `clasp.png`와 측면·위쪽 렌더에서 실제 맞잡기 형태를 확인해야 합니다.

기존 `scanned_grip.json`은 새 자세 표식이 없어 새 코드에서 거부합니다. 서버를 종료하고 `Build-QuestModel.ps1`을 다시 실행한 뒤 `Start-QuestGame.ps1`을 실행하세요. 문법 검사만 수행했으며 새 메시 생성·렌더·테스트는 실행하지 않았습니다.

## v13 손바닥 정렬과 피부 변형 수정

기존 결과는 손바닥이 V자로 마주보는 방향으로 고정돼 있어, 손가락 끝을 상대 손등으로 유도해도 손가락 마디가 위로 솟는 형태였습니다. v13은 전완에 붙은 손목 좌표계와 손바닥의 고정 잡기 좌표계를 구분합니다. 양손 손바닥 면을 서로 반대 방향으로 정렬하고, 손목에서 손바닥으로 이어지는 메시를 부드럽게 변형합니다. 손가락은 이 손바닥 좌표계에서 감싸도록 계산합니다. 재생 중에는 고정된 잡기 형태를 팔과 함께 이동시키며 별도의 손목 굽힘 애니메이션을 적용하지 않습니다.

피부 가중치도 가장 가까운 손가락 하나를 선택하던 방식에서 손가락 사이를 연속적으로 혼합하도록 변경했습니다. 손가락 뼈에서 멀리 떨어진 손바닥은 변형 영향에서 제외하고 Blender의 부피 보존 변형을 적용합니다. 이 처리는 엄지를 움직일 때 손바닥 피부가 길게 끌려가던 문제를 줄이기 위한 것입니다.

기존 `palm-wrap-v2` 메시는 다시 생성해야 합니다. 실제 새 메시의 외관과 충돌은 아직 검증하지 않았습니다. 이번 작업은 문법 검사와 기존 미리보기 확인까지만 수행했습니다.

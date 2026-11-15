"""Lightweight replay contract shared by source and standalone builds."""
import math
from pathlib import Path

from .common import ContractError, file_info, read_json


def require(condition,message):
    if not condition:
        raise ContractError(message)


VARIANT='all_ai_person_balanced'

MODEL='motion15_both_rls'

POLICY={'version':'quest-model-v1','variant':VARIANT,'model':MODEL,
        'emg_features':18,'pose_features':15,'personalization':'emg_and_pose_rls',
        'fusion':'AND','weighting':'equal_person_then_within_person_class',
        'playback':'held_out_OOF_predictions','live_sensor_supported':False}

def validate_data(data):
    require(data.get('schema_version')==1 and data.get('policy')==POLICY,'게임 입력 정책 불일치')
    require(isinstance(data.get('metrics'),dict) and all(k in data['metrics'] and math.isfinite(data['metrics'][k])
            and 0<=data['metrics'][k]<=1 for k in ('training_mean_accuracy','test_accuracy','person_mean_accuracy','invalid_recall','normal_false_reject_rate')),
            '기존 평가 지표 오류')
    require(isinstance(data.get('participants'),list) and len(data['participants'])>0,'재생 대상 없음')
    all_ids,groups=set(),set()
    for person in data['participants']:
        require(person['group'] not in groups and person['group'] not in ('P01','P02','P07'),'재생 대상 중복/보호 대상')
        groups.add(person['group'])
        require(isinstance(person['events'],list) and len(person['events'])>0,'빈 재생 기록')
        for event in person['events']:
            require(isinstance(event['id'],str) and bool(event['id']) and event['id'] not in all_ids,'중복/누락 반복 이벤트')
            all_ids.add(event['id'])
            require(all(type(event[k]) is int and event[k] in (0,1) for k in ('valid','emg_valid','pose_valid','reference_valid')),'판정 형식 오류')
            require(event['valid']==(event['emg_valid']&event['pose_valid']),'게임 AND 판정 오류')
            require(math.isfinite(event['duration_s']) and 0<event['duration_s']<=60,'반복 길이 오류')
            require(all(math.isfinite(event[k]) and event[k]>=0 for k in ('rms1','rms2')),'EMG RMS 표시 오류')
            require(len(event['angles'])>0,'팔꿈치 표시 기록 없음')
            previous=-1.
            for point in event['angles']:
                require(len(point)==2 and all(math.isfinite(v) for v in point)
                        and 0<=point[0]<event['duration_s'] and previous<point[0] and 0<=point[1]<=180,'팔꿈치 표시 시각/각도 오류')
                previous=point[0]
    return data

def load_package(package):
    root=Path(package).resolve()
    manifest=read_json(root/'manifest.json')
    require(manifest.get('schema_version')==1 and manifest.get('policy')==POLICY,'게임 패키지 버전/모델 불일치')
    require(file_info(root/'replay.json')==manifest['replay_hash'],'재생 파일 해시 변경')
    return validate_data(read_json(root/'replay.json')),manifest

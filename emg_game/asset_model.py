"""Prepare the user's textured OBJ for local GPU skinning. Never fits an EMG model."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'emg_game/static/models/quest_asset'
SCHEMA='quest-imported-arms-v1'
TEXTURES={'map':'diffuse.png','normalMap':'normal.png','roughnessMap':'roughness.png','metalnessMap':'metallic.png'}


def digest(path):
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''): result.update(block)
    return result.hexdigest()


def obj_data(path, arm_objects, fixed_objects=()):
    if set(arm_objects)&set(fixed_objects): raise ValueError("Arm and fixed objects must be separate.")
    positions=[];normals=[];uvs=[];corners=[];objects=[];name=''
    def index(text, count):
        value=int(text)
        resolved=value-1 if value>0 else count+value
        if value==0 or not 0<=resolved<count: raise ValueError('OBJ index out of range.')
        return resolved
    with path.open(encoding='utf-8-sig') as stream:
        for line in stream:
            fields=line.split()
            if not fields: continue
            if fields[0]=='v': positions.append([float(v) for v in fields[1:4]])
            elif fields[0]=='vn': normals.append([float(v) for v in fields[1:4]])
            elif fields[0]=='vt': uvs.append([float(v) for v in fields[1:3]])
            elif fields[0]=='o':
                name=' '.join(fields[1:]);objects.append(name)
            elif fields[0]=='f':
                face=[]
                for word in fields[1:]:
                    values=word.split('/')
                    if len(values)!=3 or not all(values): raise ValueError('OBJ needs UVs and normals.')
                    face.append((index(values[0],len(positions)),index(values[1],len(uvs)),
                                 index(values[2],len(normals)),2 if name in fixed_objects else int(name not in arm_objects)))
                if len(face)<3: raise ValueError('Invalid OBJ face.')
                for i in range(1,len(face)-1): corners.extend([face[0],face[i],face[i+1]])
    if not corners or not (set(arm_objects)|set(fixed_objects)).issubset(objects): raise ValueError('Configured arm or fixed objects missing.')
    # Keep UV/normal seams and rigid grip membership instead of welding only by position.
    unique,indices=np.unique(np.asarray(corners,dtype=np.int32),axis=0,return_inverse=True)
    p=np.asarray(positions,dtype=np.float32)[unique[:,0]]
    n=np.asarray(normals,dtype=np.float32)[unique[:,2]]
    uv=np.asarray(uvs,dtype=np.float32)[unique[:,1]]
    if not all(np.isfinite(a).all() for a in [p,n,uv]): raise ValueError('Non-finite OBJ attributes.')
    lengths=np.linalg.norm(n,axis=1)
    if (lengths<1e-8).any(): raise ValueError('Zero-length OBJ normal.')
    n/=lengths[:,None]
    return p,n,uv,indices.astype('<u4'),unique[:,3]==1,objects,unique[:,3]==2


def segment_distance(points,start,end):
    axis=end-start
    length=np.dot(axis,axis)
    if length<1e-10: raise ValueError('Degenerate arm anchor.')
    t=np.clip((points-start)@axis/length,0,1)
    return np.linalg.norm(points-start-t[:,None]*axis,axis=1)


def smooth(value):
    value=np.clip(value,0,1)
    return value*value*(3-2*value)


def bind_weights(points,rigid,config,fixed=None):
    weight=np.zeros(len(points),dtype=np.float32)
    for side in [0,1]:
        mask=(points[:,0]<0) if side==0 else (points[:,0]>=0)
        subset=points[mask]
        shoulder=np.asarray(config['source_shoulders'][side])
        elbow=np.asarray(config['source_elbows'][side])
        wrist=np.asarray(config['source_wrists'][side])
        upper=segment_distance(subset,shoulder,elbow)
        fore=segment_distance(subset,elbow,wrist)
        weight[mask]=smooth((upper-fore+.065)/.13)*(1-smooth((abs(subset[:,0])-.70)/.12))
    if 'deform_y_range' in config:
        low,high=config['deform_y_range']
        if not np.isfinite([low,high]).all() or high<=low: raise ValueError('Invalid deformation height range.')
        # Only the elbow seam blends; the neck and complete face must stay on the body bone.
        weight*=1-smooth((points[:,1]-low)/(high-low))
    # All clasp components use the same rigid bone, preserving the supplied finger geometry.
    weight[rigid]=1
    if fixed is not None: weight[fixed]=0
    weights=np.zeros((len(points),4),dtype='<f4');weights[:,0]=1-weight;weights[:,1]=weight
    bones=np.zeros((len(points),4),dtype='<u2');bones[:,1]=1
    return weights,bones


def prepare(config_path, output=OUTPUT, workspace=ROOT):
    config_path=Path(config_path).resolve();workspace=Path(workspace).resolve();output=Path(output)
    config=json.loads(config_path.read_text(encoding='utf-8-sig'))
    source=(workspace/config['source']).resolve()
    asset_root=(workspace/'asset').resolve()
    if not source.is_relative_to(asset_root) or source.suffix.lower()!='.obj': raise ValueError('Source must be an OBJ inside asset/.')
    if set(config['textures'])!=set(TEXTURES): raise ValueError('Four PBR texture maps are required.')
    texture_paths={key:(source.parent/name).resolve() for key,name in config['textures'].items()}
    for path in texture_paths.values():
        if not path.is_relative_to(asset_root) or path.suffix.lower()!='.png': raise ValueError('Textures must be PNG files inside asset/.')
    hashes={'source':digest(source),'config':digest(config_path),'builder':digest(Path(__file__)),
            **{key:digest(path) for key,path in texture_paths.items()}}
    manifest_path=output/'manifest.json'
    if manifest_path.is_file():
        previous=json.loads(manifest_path.read_text(encoding='utf-8'))
        if previous.get('inputs')==hashes and (output/'model.bin').is_file() and (output/'model.bin').stat().st_size==previous['binary_bytes'] and all((output/name).is_file() for name in TEXTURES.values()):
            print('사용자 3D 에셋 준비됨: 기존 변환 결과 사용')
            return manifest_path
    scale=float(config['scale']);floor=float(config['floor_y'])
    if not np.isfinite([scale,floor]).all() or scale<=0: raise ValueError('Invalid model scale/floor.')
    anchors={key:np.asarray(config[key],dtype=float) for key in ['source_elbows','source_shoulders','source_wrists']}
    if any(value.shape!=(2,3) or not np.isfinite(value).all() for value in anchors.values()): raise ValueError('Invalid anchors.')
    if not np.allclose(anchors['source_elbows'][0,1:],anchors['source_elbows'][1,1:]): raise ValueError('Elbows must share the rotation axis.')
    print('사용자 OBJ 변환 중: UV·법선·원본 맞잡기 형태 보존')
    positions,normals,uv,indices,rigid,objects,fixed=obj_data(source,config['arm_objects'],config.get('fixed_objects',[]))
    weights,bones=bind_weights(positions,rigid,config,fixed)
    offset=np.array([0.,floor,0.],dtype=np.float32)
    positions=(positions*scale+offset).astype('<f4')
    arrays={'position':positions,'normal':normals.astype('<f4'),'uv':uv.astype('<f4'),
            'skinWeight':weights,'skinIndex':bones,'index':indices}
    output.mkdir(parents=True,exist_ok=True)
    temporary=output/'model.bin.tmp';attributes={}
    with temporary.open('wb') as stream:
        stream.write(b'EMGARM01')
        for name,array in arrays.items():
            attributes[name]={'offset':stream.tell(),'count':len(array),'itemSize':array.shape[1] if array.ndim>1 else 1,
                              'type':'Uint16Array' if array.dtype.kind=='u' and array.dtype.itemsize==2 else 'Uint32Array' if array.dtype.kind=='u' else 'Float32Array'}
            stream.write(array.tobytes())
    manifest={'schema':SCHEMA,'inputs':hashes,'source':config['source'],'objects':objects,
              'vertex_count':len(positions),'triangle_count':len(indices)//3,'rigid_grip_vertices':int(rigid.sum()),'fixed_body_vertices':int(fixed.sum()),
              'binary_bytes':temporary.stat().st_size,'attributes':attributes,'binary':'/models/quest_asset/model.bin',
              'textures':{key:'/models/quest_asset/'+name for key,name in TEXTURES.items()},
              'layout':{'elbows':(anchors['source_elbows']*scale+offset).tolist(),
                        'shoulders':(anchors['source_shoulders']*scale+offset).tolist(),
                        'grip':(np.asarray(config['source_grip'])*scale+offset).tolist(),'floor_y':floor,'has_body':config.get('has_body') is True}}
    # Publish the manifest last so an interrupted first conversion cannot look complete.
    os.replace(temporary,output/'model.bin')
    for key,path in texture_paths.items():
        target=output/TEXTURES[key];temp=target.with_suffix('.png.tmp')
        temp.write_bytes(path.read_bytes());os.replace(temp,target)
    temp=output/'manifest.json.tmp';temp.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(temp,manifest_path)
    print(f'사용자 모델 적용 준비 완료: {len(indices)//3:,}개 삼각형 / {len(positions):,}개 정점')
    print('학습·정확도 재계산 없이 3D 게임 에셋만 준비했습니다.')
    return manifest_path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',default=str(ROOT/'asset_model_config.json'))
    args=parser.parse_args();prepare(args.config)


if __name__=='__main__': main()

import * as THREE from './vendor/three.core.mjs';
import {driveAngle} from './arm_model.mjs';

const PREFIX='/models/quest_asset/';
const failure=()=>new Error('사용자 모델 데이터가 올바르지 않습니다. Start-QuestGame.ps1로 다시 준비하세요.');

export function buildAssetRig(material,manifest,buffer){
  if(manifest?.schema!=='quest-imported-arms-v1' || !(buffer instanceof ArrayBuffer) ||
    buffer.byteLength!==manifest.binary_bytes || new TextDecoder().decode(new Uint8Array(buffer,0,Math.min(8,buffer.byteLength)))!=='EMGARM01')throw failure();
  const geometry=new THREE.BufferGeometry(),types={Float32Array,Uint16Array,Uint32Array};
  const specs={position:['Float32Array',3],normal:['Float32Array',3],uv:['Float32Array',2],
    skinWeight:['Float32Array',4],skinIndex:['Uint16Array',4],index:['Uint32Array',1]};
  try{
    for(const [name,[type,size]] of Object.entries(specs)){
      const a=manifest.attributes?.[name],Type=types[type];
      if(!a || a.type!==type || a.itemSize!==size || !Number.isSafeInteger(a.count) || a.count<1 ||
        !Number.isSafeInteger(a.offset) || a.offset<8 || a.offset%Type.BYTES_PER_ELEMENT ||
        a.offset+a.count*size*Type.BYTES_PER_ELEMENT>buffer.byteLength)throw failure();
      const array=new Type(buffer,a.offset,a.count*size);
      if(!array.every(Number.isFinite))throw failure();
      const attribute=new THREE.BufferAttribute(array,size);
      if(name==='index')geometry.setIndex(attribute);else geometry.setAttribute(name,attribute);
    }
    const count=geometry.getAttribute('position').count;
    if(count!==manifest.vertex_count || geometry.index.count%3 || geometry.index.count!==manifest.triangle_count*3 ||
      !geometry.index.array.every(index=>index<count))throw failure();
    for(const name of ['normal','uv','skinWeight','skinIndex'])if(geometry.getAttribute(name).count!==count)throw failure();
    const weights=geometry.getAttribute('skinWeight'),bones=geometry.getAttribute('skinIndex');
    for(let i=0;i<count;i++){
      const sum=weights.getX(i)+weights.getY(i)+weights.getZ(i)+weights.getW(i);
      if(Math.abs(sum-1)>1e-5 || weights.getX(i)<0 || weights.getY(i)<0 ||
        weights.getZ(i)!==0 || weights.getW(i)!==0 || bones.getX(i)!==0 || bones.getY(i)!==1 || bones.getZ(i)!==0 || bones.getW(i)!==0)throw failure();
    }
    const layout=manifest.layout;
    if(!layout || !Number.isFinite(layout.floor_y) || !Array.isArray(layout.elbows) || layout.elbows.length!==2 ||
      !Array.isArray(layout.shoulders) || layout.shoulders.length!==2 ||
      ![layout.grip,...layout.elbows,...layout.shoulders].every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)))throw failure();
    if(Math.abs(layout.elbows[0][1]-layout.elbows[1][1])>1e-6 || Math.abs(layout.elbows[0][2]-layout.elbows[1][2])>1e-6)throw failure();
    const root=new THREE.Bone(),hinge=new THREE.Bone();
    hinge.position.set(0,layout.elbows[0][1],layout.elbows[0][2]);root.add(hinge);
    const mesh=new THREE.SkinnedMesh(geometry,material);mesh.add(root);mesh.updateMatrixWorld(true);
    mesh.bind(new THREE.Skeleton([root,hinge]));mesh.frustumCulled=false;mesh.castShadow=true;mesh.receiveShadow=true;
    return {mesh,root,hinge,layout};
  }catch(error){geometry.dispose();throw error;}
}

export function updateAssetRig(model,input){
  const tilt=driveAngle(input);
  model.hinge.rotation.set(-tilt,0,0);model.mesh.updateMatrixWorld(true);model.mesh.skeleton.update();
  const grip=new THREE.Vector3(...model.layout.grip).sub(model.hinge.position)
    .applyQuaternion(model.hinge.quaternion).add(model.hinge.position);
  return {tilt,grip:grip.toArray()};
}

export async function loadImportedArms(){
  const fetchAsset=async(url,json=false)=>{
    if(typeof url!=='string' || !url.startsWith(PREFIX))throw failure();
    const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(60000)});
    if(!response.ok)throw new Error('사용자 모델 파일이 없습니다. Start-QuestGame.ps1을 다시 실행하세요.');
    return json?response.json():response.arrayBuffer();
  };
  const manifest=await fetchAsset(PREFIX+'manifest.json',true),loader=new THREE.TextureLoader();
  const maps=['map','normalMap','roughnessMap','metalnessMap'];
  const [buffer,...textures]=await Promise.all([fetchAsset(manifest.binary),...maps.map(key=>{
    const url=manifest.textures?.[key];if(typeof url!=='string' || !url.startsWith(PREFIX))throw failure();
    return loader.loadAsync(url);
  })]);
  textures[0].colorSpace=THREE.SRGBColorSpace;
  const material=new THREE.MeshStandardMaterial({color:0xffffff,metalness:1,roughness:1});
  maps.forEach((key,i)=>{material[key]=textures[i];});material.normalScale.set(.5,.5);
  try{return buildAssetRig(material,manifest,buffer);}
  catch(error){textures.forEach(texture=>texture.dispose());material.dispose();throw error;}
}

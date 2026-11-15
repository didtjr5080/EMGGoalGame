import * as THREE from './vendor/three.core.mjs';

export const JOINTS={elbows:[[-.32,1.03,0],[.32,1.03,0]],shoulders:[[-.72,1.27,-.10],[.72,1.27,-.10]],fraction:.76,radius:.47};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
const smooth=t=>{t=clamp(t,0,1);return t*t*(3-2*t);};
const vec=a=>new THREE.Vector3(...a);

export function repImpulse(pulse){
  if(!(pulse>0))return 0;
  const elapsed=1-clamp(pulse,0,1);
  return smooth(elapsed/.14)*(1-smooth((elapsed-.22)/.78));
}

export function driveAngle({progress,pulse,valid,angle,mode,reduced}){
  const p=clamp(progress,0,1),base=p*1.32+.10*smooth((p-.8)/.2);
  if(reduced)return base;
  const lift=['playing','paused'].includes(mode) && Number.isFinite(angle)?clamp((155-angle)/95,0,1):0;
  const reaction=repImpulse(pulse),elapsed=1-clamp(pulse,0,1);
  const rebound=pulse>0 ? Math.sin(2*Math.PI*elapsed)*Math.sin(Math.PI*elapsed)*.045 : 0;
  return clamp(base+.10*lift+reaction*(valid ? .34 : -.20)+rebound,-.16,1.48);
}

export function solvePose(input){
  const tilt=driveAngle(input),grip=[0,1.03+JOINTS.radius*Math.cos(tilt),-JOINTS.radius*Math.sin(tilt)];
  const arms=JOINTS.elbows.map((elbow,i)=>{
    const wrist=mix(elbow,grip,JOINTS.fraction);
    const up=vec(grip).sub(vec(wrist)).normalize();
    const toward=new THREE.Vector3(i===0?1:-1,0,0);
    const normal=toward.addScaledVector(up,-toward.dot(up)).normalize();
    const across=new THREE.Vector3().crossVectors(up,normal).normalize();
    return {shoulder:JOINTS.shoulders[i].slice(),elbow:elbow.slice(),wrist,grip:grip.slice(),
      up:up.toArray(),normal:normal.toArray(),across:across.toArray()};
  });
  return {tilt,grip,arms};
}

function profile(points,t){
  for(let i=1;i<points.length;i++)if(t<=points[i][0]){
    const [a,x]=points[i-1],[b,y]=points[i];return x+(y-x)*smooth((t-a)/(b-a));
  }
  return points.at(-1)[1];
}

export function buildArm(material,side){
  const neutral=solvePose({progress:0,pulse:0,valid:true,angle:155,mode:'ready',reduced:true}).arms[side];
  const shoulder=vec(neutral.shoulder),elbow=vec(neutral.elbow),wrist=vec(neutral.wrist);
  const upper=elbow.clone().sub(shoulder),fore=wrist.clone().sub(elbow);
  const upperLength=upper.length(),foreLength=fore.length(),total=upperLength+foreLength;
  const upperDir=upper.clone().normalize(),foreDir=fore.clone().normalize();
  const segments=44,radial=24,positions=[],uvs=[],indices=[],skinIndices=[],skinWeights=[];
  for(let row=0;row<=segments;row++){
    const distance=total*row/segments,isUpper=distance<=upperLength;
    const t=isUpper?distance/upperLength:(distance-upperLength)/foreLength;
    const center=isUpper?shoulder.clone().addScaledVector(upperDir,distance):elbow.clone().addScaledVector(foreDir,distance-upperLength);
    const blend=smooth((distance-upperLength+.055)/.11);
    const direction=upperDir.clone().lerp(foreDir,blend).normalize();
    const across=new THREE.Vector3().crossVectors(direction,new THREE.Vector3(0,0,1)).normalize();
    const depth=new THREE.Vector3().crossVectors(across,direction).normalize();
    const radius=isUpper?profile([[0,.082],[.18,.088],[.42,.086],[.65,.073],[.86,.052],[1,.046]],t):
      profile([[0,.046],[.2,.063],[.42,.058],[.68,.042],[1,.037]],t);
    for(let col=0;col<=radial;col++){
      const a=col/radial*Math.PI*2;
      const front=Math.pow(Math.max(0,Math.sin(a)),3),back=Math.pow(Math.max(0,-Math.sin(a)),3);
      const bulge=isUpper ? .22*Math.exp(-Math.pow((t-.43)/.23,2))*front+
        .13*Math.exp(-Math.pow((t-.52)/.32,2))*back :
        .16*Math.exp(-Math.pow((t-.25)/.25,2))*Math.pow(Math.max(0,Math.cos(a-.6)),3);
      const muscle=1+bulge+.035*Math.cos(a*3+.6*t)*Math.sin(Math.PI*t);
      const p=center.clone().addScaledVector(across,Math.cos(a)*radius*muscle*1.05).addScaledVector(depth,Math.sin(a)*radius*.94);
      positions.push(p.x,p.y,p.z);uvs.push(col/radial,row/segments);
      skinIndices.push(0,1,0,0);skinWeights.push(1-blend,blend,0,0);
      if(row<segments && col<radial){
        const a0=row*(radial+1)+col,b=a0+radial+1;
        indices.push(a0,b,a0+1,b,b+1,a0+1);
      }
    }
  }
  // Close both ends inside the shoulder and wrist overlaps.
  for(const [row,point] of [[0,shoulder],[segments,wrist]]){
    const center=positions.length/3;positions.push(point.x,point.y,point.z);uvs.push(.5,row/segments);
    skinIndices.push(row===0?0:1,0,0,0);skinWeights.push(1,0,0,0);
    for(let col=0;col<radial;col++){
      const a=row*(radial+1)+col;
      if(row===0)indices.push(center,a,a+1);else indices.push(center,a+1,a);
    }
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));
  geometry.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(skinIndices,4));
  geometry.setAttribute('skinWeight',new THREE.Float32BufferAttribute(skinWeights,4));
  geometry.setIndex(indices);geometry.computeVertexNormals();
  const root=new THREE.Bone(),hinge=new THREE.Bone(),end=new THREE.Bone();
  root.position.copy(shoulder);hinge.position.copy(elbow).sub(shoulder);end.position.copy(wrist).sub(elbow);
  root.add(hinge);hinge.add(end);
  const mesh=new THREE.SkinnedMesh(geometry,material);mesh.add(root);mesh.updateMatrixWorld(true);
  mesh.bind(new THREE.Skeleton([root,hinge,end]));mesh.castShadow=true;mesh.receiveShadow=true;
  // The wrist and elbow bounds move under skinning, so source-space culling is inappropriate.
  mesh.frustumCulled=false;
  return {mesh,root,hinge,end,restFore:foreDir,upperLength,foreLength};
}

export function updateArm(arm,pose){
  const direction=vec(pose.wrist).sub(vec(pose.elbow)).normalize();
  arm.hinge.quaternion.setFromUnitVectors(arm.restFore,direction);
  arm.mesh.updateMatrixWorld(true);arm.mesh.skeleton.update();
}

export function buildHand(material,side,asset){
  if(asset?.schema!=='emg-scanned-grip-v1' || !asset.hands?.[side])
    throw new Error('Scanned hand asset missing. Run scripts/Build-QuestModel.ps1.');
  if(asset.grip_style!=='palm-wrap-v3' || asset.wrist_fraction!==JOINTS.fraction)
    throw new Error('Old grip model. Rebuild with scripts/Build-QuestModel.ps1.');
  const geometry=new THREE.BufferGeometryLoader().parse(asset.hands[side]);
  const position=geometry.getAttribute('position');
  if(!position || position.count<5000 || !geometry.index || geometry.index.count<3 || geometry.index.count%3 ||
    geometry.getAttribute('normal')?.count!==position.count || geometry.getAttribute('uv')?.count!==position.count){
    geometry.dispose();throw new Error('Scanned hand geometry is incomplete. Rebuild the model.');
  }
  for(const name of ['position','normal','uv'])if(!geometry.getAttribute(name).array.every(Number.isFinite)){
    geometry.dispose();throw new Error('Scanned hand geometry contains non-finite values.');
  }
  if(!geometry.index.array.every(i=>i<position.count)){
    geometry.dispose();throw new Error('Scanned hand indices are invalid.');
  }
  const group=new THREE.Group(),skin=new THREE.Mesh(geometry,material);
  skin.name='scanned-hand';skin.castShadow=true;skin.receiveShadow=true;group.add(skin);
  group.userData={fingerCount:5,side,handedness:'right',joints:asset.joints?.[side],source:asset.source};
  return group;
}

export function updateHand(hand,pose){
  hand.position.fromArray(pose.wrist);
  const basis=new THREE.Matrix4().makeBasis(vec(pose.across),vec(pose.up),vec(pose.normal));
  hand.quaternion.setFromRotationMatrix(basis);hand.updateMatrixWorld(true);
}

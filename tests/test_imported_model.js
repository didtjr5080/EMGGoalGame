"use strict";
const test=require('node:test'),assert=require('node:assert/strict');
const core=import('../emg_game/static/vendor/three.core.mjs');
const importer=import('../emg_game/static/imported_model.mjs');
const input={progress:0,pulse:0,valid:true,angle:155,mode:'playing',reduced:false};
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);

function fixture(){
  const data={
    position:new Float32Array([-.7,1.5,0,-.4,1.06,-.016,-.17,1.5,.05,-.04,1.66,.02,.04,1.66,.02,.4,1.06,-.016,.7,1.5,0]),
    normal:new Float32Array(Array.from({length:7},()=>[0,0,1]).flat()),uv:new Float32Array(14),
    skinWeight:new Float32Array([1,0,0,0,.5,.5,0,0,0,1,0,0,0,1,0,0,0,1,0,0,.5,.5,0,0,1,0,0,0]),
    skinIndex:new Uint16Array(Array.from({length:7},()=>[0,1,0,0]).flat()),index:new Uint32Array([0,1,2,2,3,4,4,5,6])};
  const buffer=new ArrayBuffer(8+Object.values(data).reduce((n,a)=>n+a.byteLength,0));
  new Uint8Array(buffer,0,8).set(new TextEncoder().encode('EMGARM01'));
  const attributes={};let offset=8;
  for(const [name,array] of Object.entries(data)){
    const size=name==='index'?1:name==='uv'?2:name.startsWith('skin')?4:3;
    attributes[name]={offset,count:array.length/size,itemSize:size,type:array.constructor.name};
    new array.constructor(buffer,offset,array.length).set(array);offset+=array.byteLength;
  }
  return {buffer,manifest:{schema:'quest-imported-arms-v1',binary_bytes:buffer.byteLength,vertex_count:7,triangle_count:3,attributes,
    layout:{floor_y:.98,elbows:[[-.4,1.06,-.016],[.4,1.06,-.016]],shoulders:[[-.7,1.5,0],[.7,1.5,0]],grip:[0,1.676,.048]}}};
}

function release(model){model.mesh.geometry.dispose();model.mesh.skeleton.dispose();}

test('each valid repetition shoves quickly, settles, and reaches a stronger finishing angle',async()=>{
  const {driveAngle,repImpulse}=await import('../emg_game/static/arm_model.mjs');
  for(let step=0;step<10;step++){
    const before=driveAngle({...input,progress:step/10});
    const after=driveAngle({...input,progress:(step+1)/10});
    assert.ok(after-before>.13);
  }
  assert.equal(repImpulse(1),0);assert.equal(repImpulse(0),0);
  assert.ok(repImpulse(.86)>.99);
  assert.ok(repImpulse(.86)>repImpulse(.4) && repImpulse(.4)>repImpulse(.1));
  const base=driveAngle({...input,progress:.4});
  assert.ok(driveAngle({...input,progress:.4,pulse:.84})-base>.30);
  assert.ok(driveAngle({...input,progress:.4,pulse:.84,valid:false})<base);
  assert.ok(driveAngle({...input,progress:1,mode:'complete'})>1.4);
  for(const valid of [true,false])for(let step=0;step<=100;step++){
    const angle=driveAngle({...input,progress:step/100,pulse:.84,valid});
    assert.ok(angle>=-.16 && angle<=1.48);
  }
  close(driveAngle({...input,progress:.4,reduced:true,pulse:.84}),driveAngle({...input,progress:.4,reduced:true}));
});

test('supplied clasp stays rigid; elbows and shoulders remain fixed through every repetition',async()=>{
  const {buildAssetRig,updateAssetRig}=await importer,{MeshStandardMaterial,Vector3}=await core;
  const {buffer,manifest}=fixture(),material=new MeshStandardMaterial(),model=buildAssetRig(material,manifest,buffer);
  const position=model.mesh.geometry.getAttribute('position'),before=Array.from(position.array);
  const world=i=>model.mesh.applyBoneTransform(i,new Vector3().fromBufferAttribute(position,i));
  for(let i=0;i<=30;i++){
    updateAssetRig(model,{...input,progress:i/30,pulse:.5});
    for(const index of [0,1,5,6]){
      const actual=world(index),original=new Vector3().fromBufferAttribute(position,index);
      close(actual.distanceTo(original),0);
    }
    close(world(3).distanceTo(world(4)),.08);
  }
  assert.deepEqual(Array.from(position.array),before);
  const a=updateAssetRig(model,{...input,progress:.5}),b=updateAssetRig(model,{...input,progress:.5,pulse:.5});
  assert.notDeepEqual(a.grip,b.grip);
  release(model);material.dispose();
});

test('invalid binary layout or bone weights fail before rendering',async()=>{
  const {buildAssetRig}=await importer,{MeshStandardMaterial}=await core,material=new MeshStandardMaterial();
  const {buffer,manifest}=fixture();
  assert.throws(()=>buildAssetRig(material,{...manifest,binary_bytes:1},buffer));
  const bad={...manifest,attributes:{...manifest.attributes,position:{...manifest.attributes.position,offset:buffer.byteLength}}};
  assert.throws(()=>buildAssetRig(material,bad,buffer));
  new Float32Array(buffer,manifest.attributes.skinWeight.offset,28)[0]=.1;
  assert.throws(()=>buildAssetRig(material,manifest,buffer));material.dispose();
});

test('prepared user model loads with its original UVs, textures and rigid clasp components',async()=>{
  const {readFile}=require('node:fs/promises'),path=require('node:path');
  const folder=path.join(__dirname,'../emg_game/static/models/quest_asset');
  const manifest=JSON.parse(await readFile(path.join(folder,'manifest.json'),'utf8'));
  const bytes=await readFile(path.join(folder,'model.bin'));
  const {MeshStandardMaterial}=await core,{buildAssetRig}=await importer,material=new MeshStandardMaterial();
  const model=buildAssetRig(material,manifest,bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  assert.ok(manifest.rigid_grip_vertices>0);assert.equal(Object.keys(manifest.textures).length,4);
  assert.ok(manifest.objects.includes('root.2'));assert.ok(manifest.objects.includes('root.0'));
  release(model);material.dispose();
});

test('prepared full-body model keeps the head fixed while the clasp moves',async()=>{
  const {readFile}=require('node:fs/promises'),path=require('node:path');
  const folder=path.join(__dirname,'../emg_game/static/models/quest_asset');
  const manifest=JSON.parse(await readFile(path.join(folder,'manifest.json'),'utf8'));
  const bytes=await readFile(path.join(folder,'model.bin'));
  const {MeshStandardMaterial,Vector3}=await core,{buildAssetRig,updateAssetRig}=await importer;
  const material=new MeshStandardMaterial();
  const model=buildAssetRig(material,manifest,bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  assert.equal(manifest.layout.has_body,true);assert.ok(manifest.fixed_body_vertices>0);
  const positions=model.mesh.geometry.getAttribute('position'),weights=model.mesh.geometry.getAttribute('skinWeight');
  let head=0,hand=-1,best=Infinity;
  const grip=new Vector3(...manifest.layout.grip);
  for(let i=0;i<positions.count;i++){
    if(positions.getY(i)>positions.getY(head))head=i;
    if(weights.getY(i)===1){
      const distance=new Vector3().fromBufferAttribute(positions,i).distanceToSquared(grip);
      if(distance<best){hand=i;best=distance;}
    }
  }
  assert.equal(weights.getY(head),0);assert.ok(hand>=0);
  const world=i=>model.mesh.applyBoneTransform(i,new Vector3().fromBufferAttribute(positions,i));
  updateAssetRig(model,input);const headBefore=world(head),handBefore=world(hand);
  for(const progress of [0,.25,.5,.75,1]){
    updateAssetRig(model,{...input,progress});close(world(head).distanceTo(headBefore),0);
  }
  assert.ok(world(hand).distanceTo(handBefore)>.1);
  release(model);material.dispose();
});

test('actual lower faces stay fixed and both forearms move without surface stretching',async()=>{
  const {readFile}=require('node:fs/promises'),path=require('node:path');
  const folder=path.join(__dirname,'../emg_game/static/models/quest_asset');
  const manifest=JSON.parse(await readFile(path.join(folder,'manifest.json'),'utf8'));
  const config=JSON.parse(await readFile(path.join(__dirname,'../asset_model_config.json'),'utf8'));
  const bytes=await readFile(path.join(folder,'model.bin'));
  const {MeshStandardMaterial,Vector3}=await core,{buildAssetRig,updateAssetRig}=await importer;
  const material=new MeshStandardMaterial();
  const model=buildAssetRig(material,manifest,bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  const positions=model.mesh.geometry.getAttribute('position'),weights=model.mesh.geometry.getAttribute('skinWeight');
  const faces=[],forearms=[[],[]];
  for(let i=0;i<positions.count;i++){
    const x=positions.getX(i)/config.scale,y=(positions.getY(i)-config.floor_y)/config.scale,w=weights.getY(i);
    if(w!==0 && w!==1)assert.ok(y<config.deform_y_range[1], 'Blended weights leaked beyond the elbow region');
    if(Math.abs(x)>.3 && y>.65){faces.push(i);assert.equal(w,0,'Lower face or jaw has moving weights');}
    if(Math.abs(x)>.03 && Math.abs(x)<.24 && y>.3 && y<.5){forearms[x<0?0:1].push(i);assert.equal(w,1,'Forearm is frozen');}
  }
  assert.ok(faces.length>1000);assert.ok(forearms.every(ids=>ids.length>1000));
  const world=i=>model.mesh.applyBoneTransform(i,new Vector3().fromBufferAttribute(positions,i));
  updateAssetRig(model,input);
  const sampleFaces=faces.filter((_,i)=>i%151===0),before=sampleFaces.map(world);
  const arms=forearms.map(ids=>ids[Math.floor(ids.length/2)]),armBefore=arms.map(world);
  const movingDistance=world(arms[0]).distanceTo(world(arms[1]));
  for(const progress of [0,.1,.25,.4,.65,.85,1]){
    updateAssetRig(model,{...input,progress});
    sampleFaces.forEach((id,i)=>close(world(id).distanceTo(before[i]),0));
    close(world(arms[0]).distanceTo(world(arms[1])),movingDistance);
  }
  arms.forEach((id,i)=>assert.ok(world(id).distanceTo(armBefore[i])>.1));
  release(model);material.dispose();
});

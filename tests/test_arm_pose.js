"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const model=import("../emg_game/static/arm_model.mjs");
const core=import("../emg_game/static/vendor/three.core.mjs");
const style=import("../emg_game/static/arena_style.mjs");
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const distance=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
const input={progress:0,pulse:0,valid:true,angle:155,mode:"playing",reduced:false};
function aligned(a,b,c){const u=b.map((v,i)=>v-a[i]),v=c.map((x,i)=>x-b[i]);close(u.reduce((s,x,i)=>s+x*v[i],0)/(Math.hypot(...u)*Math.hypot(...v)),1);}
function release(object){object.traverse(child=>{if(child.geometry)child.geometry.dispose();if(child.skeleton)child.skeleton.dispose();});}

test("3D elbows and limb lengths remain fixed with a shared grip and straight wrists",async()=>{
  const {solvePose}=await model,neutral=solvePose(input);
  for(let step=0;step<=100;step++)for(const reaction of [{pulse:0},{pulse:.5,valid:true},{pulse:.5,valid:false}]){
    const pose=solvePose({...input,progress:step/100,angle:55,...reaction});
    assert.deepEqual(pose.arms[0].grip,pose.arms[1].grip);
    pose.arms.forEach((arm,i)=>{
      const original=neutral.arms[i];
      assert.deepEqual(arm.elbow,original.elbow);assert.deepEqual(arm.shoulder,original.shoulder);
      close(distance(arm.shoulder,arm.elbow),distance(original.shoulder,original.elbow));
      close(distance(arm.elbow,arm.wrist),distance(original.elbow,original.wrist));
      close(distance(arm.wrist,arm.grip),distance(original.wrist,original.grip));
      aligned(arm.elbow,arm.wrist,arm.grip);
      close(Math.hypot(...arm.up),1);close(Math.hypot(...arm.normal),1);
      close(arm.up.reduce((sum,v,j)=>sum+v*arm.normal[j],0),0);
    });
  }
});

test("continuous progress and each repetition animate the 3D pose",async()=>{
  const {solvePose,driveAngle}=await model;
  const pose=solvePose({...input,progress:.5});
  assert.notDeepEqual(solvePose({...input,progress:.6}).grip,pose.grip);
  assert.ok(driveAngle({...input,progress:.5,pulse:.5})>driveAngle({...input,progress:.5}));
  assert.ok(driveAngle({...input,progress:.5,pulse:.5,valid:false})<driveAngle({...input,progress:.5}));
  assert.ok(driveAngle({...input,angle:55})>driveAngle(input));
  close(driveAngle({...input,reduced:true,pulse:.5}),driveAngle({...input,reduced:true}));
});

test("actual skinned 3D arm geometry has finite vertices, valid indices and normalized weights",async()=>{
  const {buildArm}=await model,{MeshStandardMaterial,REVISION}=await core;assert.equal(REVISION,'187');
  const material=new MeshStandardMaterial();
  for(const side of [0,1]){
    const arm=buildArm(material,side),geometry=arm.mesh.geometry;
    assert.ok(arm.mesh.isSkinnedMesh);assert.equal(arm.mesh.skeleton.bones.length,3);
    for(const name of ['position','normal','uv'])assert.ok(Array.from(geometry.getAttribute(name).array).every(Number.isFinite));
    const weights=geometry.getAttribute('skinWeight'),boneIndex=geometry.getAttribute('skinIndex');
    for(let i=0;i<weights.count;i++){
      close(weights.getX(i)+weights.getY(i)+weights.getZ(i)+weights.getW(i),1);
      assert.ok(boneIndex.getX(i)<3 && boneIndex.getY(i)<3);
    }
    assert.ok(Array.from(geometry.index.array).every(i=>i<geometry.getAttribute('position').count));
    release(arm.mesh);
  }
  material.dispose();
});

test("bone animation reaches the computed wrist without stretching source geometry",async()=>{
  const {buildArm,updateArm,solvePose}=await model,{MeshStandardMaterial,Vector3}=await core;
  const material=new MeshStandardMaterial();
  for(const side of [0,1]){
    const arm=buildArm(material,side),before=Array.from(arm.mesh.geometry.getAttribute('position').array);
    for(let step=0;step<=30;step++){
      const target=solvePose({...input,progress:step/30,pulse:.5}).arms[side];updateArm(arm,target);
      const actual=arm.end.getWorldPosition(new Vector3()).toArray();actual.forEach((v,i)=>close(v,target.wrist[i]));
      close(arm.hinge.scale.x,1);close(arm.hinge.scale.y,1);close(arm.hinge.scale.z,1);
    }
    assert.deepEqual(Array.from(arm.mesh.geometry.getAttribute('position').array),before);
    release(arm.mesh);
  }
  material.dispose();
});

async function scannedAsset(){
  const {readFile}=require('node:fs/promises'),path=require('node:path');
  return JSON.parse(await readFile(path.join(__dirname,'../emg_game/static/models/scanned_grip.json'),'utf8'));
}

test("real scan hand geometry is complete and follows the forearm without wrist bending",async()=>{
  const {buildHand,updateHand,solvePose,JOINTS}=await model,{MeshStandardMaterial,Vector3}=await core;
  const asset=await scannedAsset(),material=new MeshStandardMaterial();
  assert.equal(asset.schema,'emg-scanned-grip-v1');assert.equal(asset.units,'metres');
  assert.equal(asset.license,'CC BY 4.0');assert.equal(asset.creator,'Artec 3D');
  assert.equal(asset.grip_style,'palm-wrap-v3','Rebuild the palm grip with scripts/Build-QuestModel.ps1');
  close(asset.wrist_fraction,JOINTS.fraction);
  assert.equal(asset.source_sha256,'a6a6f063fc5a8f79c57abedca793674ca8acd376ae1698ae654e469905ffb0db');
  for(const side of [0,1]){
    const hand=buildHand(material,side,asset),skin=hand.getObjectByName('scanned-hand'),g=skin.geometry;
    assert.equal(hand.children.length,1);assert.equal(hand.userData.handedness,'right');
    assert.equal(hand.userData.fingerCount,5);assert.ok(g.getAttribute('position').count>=5000);
    assert.deepEqual(Object.keys(hand.userData.joints),['index','middle','ring','little','thumb']);
    for(const chain of Object.values(hand.userData.joints)){
      assert.equal(chain.length,4);
      chain.forEach(p=>assert.ok(p.every(Number.isFinite)));
      for(let j=1;j<4;j++)assert.ok(distance(chain[j],chain[j-1])>.008);
    }
    for(const attr of ['position','normal','uv'])assert.ok(Array.from(g.getAttribute(attr).array).every(Number.isFinite));
    assert.ok(Array.from(g.index.array).every(i=>i<g.getAttribute('position').count));
    g.computeBoundingBox();const size=g.boundingBox.getSize(new Vector3());
    assert.ok(size.y>.15 && size.y<.4);assert.ok(size.x>.08 && size.x<.3);
    for(const progress of [0,.5,1]){
      const target=solvePose({...input,progress}).arms[side];updateHand(hand,target);
      hand.position.toArray().forEach((v,i)=>close(v,target.wrist[i]));
      const up=new Vector3(0,1,0).applyQuaternion(hand.quaternion).toArray();up.forEach((v,i)=>close(v,target.up[i]));
      close(hand.matrixWorld.determinant(),1);
    }
    release(hand);
  }
  material.dispose();
});

test("missing or malformed scan is rejected instead of silently showing the old hand",async()=>{
  const {buildHand}=await model,{MeshStandardMaterial}=await core,material=new MeshStandardMaterial();
  assert.throws(()=>buildHand(material,0),/asset missing/);
  assert.throws(()=>buildHand(material,0,{schema:'old-hand',hands:[]}),/asset missing/);
  const asset=await scannedAsset();
  assert.throws(()=>buildHand(material,0,{...asset,grip_style:'old-grip'}),/Old grip model/);
  const broken={...asset,hands:[{data:{attributes:{position:{itemSize:3,type:'Float32Array',array:[0,0,0]}}}}]};
  assert.throws(()=>buildHand(material,0,broken),/incomplete/);
  material.dispose();
});

test("original arena photograph covers the viewport without stretching or leaving its bounds",async()=>{
  const {photoCrop}=await style;
  for(const [w,h] of [[360,590],[1000,790],[1600,840]]){
    const {repeat,offset}=photoCrop(w,h,1664,944);
    repeat.forEach((v,i)=>{assert.ok(v>0 && v<=1);close(offset[i]+v/2,.5);assert.ok(offset[i]>=0 && offset[i]+v<=1);});
    close((1664*repeat[0])/(944*repeat[1]),w/h);
  }
});

test("engraving integrates with the bundled real standard shader and keeps the ivory palette",async()=>{
  const {engravedMaterial}=await style;
  const {ShaderLib}=await import("../emg_game/static/vendor/three.module.mjs");
  const material=engravedMaterial(),shader={vertexShader:ShaderLib.standard.vertexShader,fragmentShader:ShaderLib.standard.fragmentShader};
  material.onBeforeCompile(shader);
  assert.ok(shader.vertexShader.includes('vEngravingUv = uv;'));
  assert.ok(shader.fragmentShader.includes('etchShadow') && shader.fragmentShader.includes('etchContour'));
  assert.ok(shader.fragmentShader.includes('#include <opaque_fragment>'));
  assert.ok(material.color.r>material.color.b);
  assert.throws(()=>material.onBeforeCompile({vertexShader:'',fragmentShader:''}),/incompatible/);
  material.dispose();
});

import * as THREE from './vendor/three.module.mjs';
import {loadImportedArms,updateAssetRig} from './imported_model.mjs';
import {photoCrop} from './arena_style.mjs';
import {repImpulse} from './arm_model.mjs';

function mesh(geometry,material,parent,position){
  const result=new THREE.Mesh(geometry,material);if(position)result.position.set(...position);
  result.castShadow=true;result.receiveShadow=true;parent.add(result);return result;
}
function roundedBody(parent,material,position,scale){
  const result=mesh(new THREE.SphereGeometry(1,28,20),material,parent,position);result.scale.set(...scale);return result;
}
function bar(parent,material,a,b,radius){
  const start=new THREE.Vector3(...a),end=new THREE.Vector3(...b),length=start.distanceTo(end);
  const result=mesh(new THREE.CapsuleGeometry(radius,Math.max(0,length-2*radius),6,12),material,parent);
  result.position.copy(start).add(end).multiplyScalar(.5);
  result.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),end.sub(start).normalize());return result;
}

export class QuestArena {
  constructor(canvas){
    this.renderer=new THREE.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance'});
    this.renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio||1,1.75));
    this.renderer.outputColorSpace=THREE.SRGBColorSpace;this.renderer.toneMapping=THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure=1.0;this.renderer.shadowMap.enabled=true;this.renderer.shadowMap.type=THREE.PCFShadowMap;
    this.scene=new THREE.Scene();this.scene.background=new THREE.Color('#10151d');
    this.camera=new THREE.PerspectiveCamera(35,1,.05,12);this.camera.position.set(.16,1.60,2.3);this.camera.lookAt(0,1.35,0);
    this.contextLost=false;
    canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();this.contextLost=true;});
    canvas.addEventListener('webglcontextrestored',()=>{this.contextLost=false;});
    this.gripLight=new THREE.PointLight(0x67e7df,0,1.2,2);this.scene.add(this.gripLight);
    this.width=0;this.height=0;this.reset();
    const background=new Promise(resolve=>new THREE.TextureLoader().load('/images/arm-wrestling-arena.png',texture=>{
      texture.colorSpace=THREE.SRGBColorSpace;this.backdrop=texture;this.scene.background=texture;
      this.resizeBackdrop();resolve([]);
    },undefined,()=>resolve(['arm-wrestling-arena.png'])));
    const imported=loadImportedArms().then(model=>{
      this.model=model;this.buildStage(model.layout);this.scene.add(model.mesh);
    });
    this.ready=Promise.all([background,imported]).then(([missing])=>missing);
  }
  buildStage(layout){
    const scene=this.scene;
    scene.add(new THREE.HemisphereLight(0xfff0d4,0x0b1924,1.25));
    const key=new THREE.DirectionalLight(0xffecd0,3.0);key.position.set(-1.8,3,2);key.castShadow=true;
    key.shadow.mapSize.set(1024,1024);key.shadow.camera.left=-2;key.shadow.camera.right=2;
    key.shadow.camera.top=2.5;key.shadow.camera.bottom=-1;key.shadow.normalBias=.015;scene.add(key);
    const rim=new THREE.DirectionalLight(0xd7e8e4,1.15);rim.position.set(1.7,2,-2);scene.add(rim);
    const wood=new THREE.MeshStandardMaterial({color:0x352c24,roughness:.82,metalness:.08});
    const steel=new THREE.MeshStandardMaterial({color:0x222b33,roughness:.4,metalness:.65});
    const edge=new THREE.MeshStandardMaterial({color:0xb88d50,roughness:.42,metalness:.6});
    const pad=new THREE.MeshStandardMaterial({color:0x52292b,roughness:.86});
    mesh(new THREE.BoxGeometry(1.9,.10,1.08),wood,scene,[0,.88,0]);
    mesh(new THREE.BoxGeometry(1.94,.045,1.12),steel,scene,[0,.815,0]);
    for(const z of [-.535,.535])mesh(new THREE.BoxGeometry(1.92,.018,.018),edge,scene,[0,.923,z]);
    for(const x of [-.74,.74])for(const z of [-.37,.37])bar(scene,steel,[x,.08,z],[x,.82,z],.036);
    for(const elbow of layout.elbows){
      mesh(new THREE.BoxGeometry(.26,.055,.29),pad,scene,[elbow[0],layout.floor_y-.0275,elbow[2]]);
      mesh(new THREE.BoxGeometry(.28,.012,.31),steel,scene,[elbow[0],layout.floor_y-.061,elbow[2]]);
    }
    mesh(new THREE.BoxGeometry(.34,.045,.20),pad,scene,[0,.95,-.425]);
    for(const x of [-.64,.64])bar(scene,steel,[x,.93,.38],[x,1.15,.38],.024);
    // Cropped jersey torsos anchor the shoulders instead of floating arm ends.
    if(!layout.has_body)[0x10191e,0x10191e].forEach((color,i)=>{
      const sign=i===0?-1:1,shirt=new THREE.MeshStandardMaterial({color,roughness:.92});
      const shoulder=layout.shoulders[i];
      roundedBody(scene,shirt,[shoulder[0]+sign*.15,shoulder[1]-.14,shoulder[2]-.13],[.20,.32,.23]);
      roundedBody(scene,shirt,[shoulder[0]+sign*.04,shoulder[1],shoulder[2]-.10],[.10,.16,.17]);
    });
  }
  resizeBackdrop(){
    if(!this.backdrop || !this.width || !this.height)return;
    const crop=photoCrop(this.width,this.height,this.backdrop.image.width,this.backdrop.image.height);
    this.backdrop.repeat.set(...crop.repeat);this.backdrop.offset.set(...crop.offset);this.backdrop.updateMatrix();
  }
  reset(){this.position=0;this.lastTime=null;}
  line(c,a,b,color,width){c.strokeStyle=color;c.lineWidth=width;c.lineCap='round';c.beginPath();c.moveTo(...a);c.lineTo(...b);c.stroke();}
  draw(c,w,h,input){
    if(this.contextLost)throw new Error('3D graphics context lost; reload the page');
    if(w<=0 || h<=0)return;
    const {progress,pulse,valid,angle,mode,now,reduced}=input;
    const dt=this.lastTime===null?0:Math.min(.1,(now-this.lastTime)/1000);this.lastTime=now;
    this.position=reduced?progress:this.position+(progress-this.position)*(1-Math.exp(-dt*9));
    if(w!==this.width || h!==this.height){
      this.width=w;this.height=h;this.renderer.setSize(w,h,false);this.camera.aspect=w/h;
      // Keep both elbow pads visible on portrait layouts.
      const distance=Math.max(2.5,1.9/(2*Math.tan(35*Math.PI/360)*(w/h)));this.camera.position.set(distance*.07,1.60,distance);this.camera.lookAt(0,1.35,0);this.camera.updateProjectionMatrix();
      this.resizeBackdrop();
    }
    const pose=updateAssetRig(this.model,{...input,progress:this.position});
    const impact=reduced?0:repImpulse(pulse);
    const fov=35-(valid?1.8:.7)*impact;
    if(Math.abs(this.camera.fov-fov)>.0001){this.camera.fov=fov;this.camera.updateProjectionMatrix();}
    this.gripLight.position.fromArray(pose.grip);this.gripLight.color.set(valid?0xa4bdd4:0xc88689);
    this.gripLight.intensity=impact*.12;
    this.renderer.render(this.scene,this.camera);
    c.clearRect(0,0,w,h);
    if(!reduced && pulse>0){
      const screen=new THREE.Vector3(...pose.grip).project(this.camera),gx=(screen.x*.5+.5)*w,gy=(-screen.y*.5+.5)*h;
      c.save();c.globalAlpha=pulse;c.fillStyle=valid?'#edf4f8':'#e9b9b9';
      c.font="600 19px 'Malgun Gothic',sans-serif";c.textAlign='center';
      c.fillText(valid?'+1':'다시 시도',gx,gy-38-(1-pulse)*18);c.restore();
    }
    if(mode==='paused' && pulse<=0){
      c.fillStyle='#26323a80';c.fillRect(0,0,w,h);c.fillStyle='#f4f7f9';
      c.font="500 15px 'Malgun Gothic',sans-serif";c.textAlign='center';c.fillText('일시정지',w*.5,h*.45);
    }
  }
  dispose(){
    const geometries=new Set(),materials=new Set(),textures=new Set();
    this.scene.traverse(object=>{if(object.geometry)geometries.add(object.geometry);if(object.material)materials.add(object.material);if(object.skeleton)object.skeleton.dispose();});
    for(const material of materials){for(const key of ['map','normalMap','roughnessMap','metalnessMap','bumpMap'])if(material[key])textures.add(material[key]);material.dispose();}
    if(this.backdrop)textures.add(this.backdrop);
    for(const geometry of geometries)geometry.dispose();for(const texture of textures)texture.dispose();
    this.renderer.dispose();
  }
}

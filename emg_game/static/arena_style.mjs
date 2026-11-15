import {MeshStandardMaterial} from './vendor/three.core.mjs';

export function photoCrop(width,height,imageWidth,imageHeight){
  const view=width/height,image=imageWidth/imageHeight;
  const repeat=view<image?[view/image,1]:[1,image/view];
  return {repeat,offset:repeat.map(v=>(1-v)/2)};
}

export function engravedMaterial(){
  const material=new MeshStandardMaterial({color:0xf0e6cd,metalness:.16,roughness:.64});
  material.customProgramCacheKey=()=> 'rep-ivory-engraving-v1';
  material.onBeforeCompile=shader=>{
    if(!shader.vertexShader.includes('#include <begin_vertex>') || !shader.fragmentShader.includes('#include <opaque_fragment>'))
      throw new Error('Engraving shader is incompatible with the bundled renderer');
    shader.vertexShader='varying vec2 vEngravingUv;\n'+shader.vertexShader;
    shader.vertexShader=shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nvEngravingUv = uv;');
    shader.fragmentShader='varying vec2 vEngravingUv;\n'+shader.fragmentShader;
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
      float etchLight = dot(outgoingLight, vec3(0.2126, 0.7152, 0.0722));
      float etchShadow = 1.0 - smoothstep(0.12, 1.1, etchLight);
      float etchFlow = vEngravingUv.x * 96.0 + vEngravingUv.y * 30.0 + sin(vEngravingUv.y * 14.0) * 3.0;
      float etchCross = vEngravingUv.y * 144.0 - vEngravingUv.x * 12.0;
      float etchLine = 1.0 - smoothstep(0.07, 0.07 + clamp(fwidth(etchFlow), 0.03, 0.35), abs(fract(etchFlow) - 0.5));
      float etchHatch = 1.0 - smoothstep(0.06, 0.06 + clamp(fwidth(etchCross), 0.03, 0.35), abs(fract(etchCross) - 0.5));
      vec3 etchInk = vec3(0.004, 0.012, 0.016);
      outgoingLight = mix(outgoingLight, etchInk, max(etchLine * (0.12 + 0.68 * etchShadow), etchHatch * etchShadow * 0.58));
      float etchContour = 1.0 - smoothstep(0.12, 0.30, abs(normal.z));
      outgoingLight = mix(outgoingLight, etchInk, etchContour * 0.88);
      #include <opaque_fragment>
    `);
  };
  return material;
}

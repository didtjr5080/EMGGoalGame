import {setupAI} from './ai.js';
export function setupSettings({request, setState, getState, showError, isBusy}) {
  const $ = id => document.getElementById(id);
  const aiUI=setupAI({request,setState,showError});
  let pending=false, loading=false, stopped=false, previewPending=false, lastLive=null, savedPort='', revision=0;
  let sessionPreviewPending=false;
  const phases={none:'연결 후 안정 보정을 시작하세요.',rest:'힘을 빼고 팔을 편 자세를 3초 유지하세요.',
    rest_done:'안정 보정 완료. 팔을 굽혀 힘을 준 채 수축 보정을 진행하세요.',active:'팔을 굽혀 힘을 준 자세를 3초 유지하세요.',complete:'보정 완료. 팔을 편 상태에서 게임을 시작하세요.'};
  function update(state) {
    aiUI.update(state);
    const t=state.telemetry;
    if (!t) return;
    lastLive=state;
    const showCamera=state.source==='live' && t.connected;
    $('liveCameraBlock').hidden=!showCamera;
    $('liveCameraStatus').textContent=t.fresh?'자세 인식 중':'자세·신호 확인 중';
    $('liveCameraHint').textContent=t.auto_resume?'자세가 다시 인식되면 자동으로 이어집니다. 팔을 펴고 준비하세요.':t.fresh?'어깨·팔꿈치·손목과 골반을 화면 안에 유지하세요.':'운동하는 사람만 화면에 나오도록 하고 팔과 골반을 보여주세요.';
    if(showCamera && !document.hidden && !sessionPreviewPending) {
      sessionPreviewPending=true;
      $('sessionCameraPreview').src=`/api/camera.jpg?t=${Date.now()}`;
    }
    if(!showCamera)$('sessionCameraPreview').hidden=true;
    $('deviceStatus').textContent=Object.values(t.errors).join(' / ') || (t.fresh?'캠 · EMG 정상':'캠 · EMG 신호 대기 / 팔과 몸통이 보이도록 앉으세요.');
    $('calibrationStatus').textContent=phases[t.calibration];
    $('calibrationProgress').value=t.calibration==='complete'?1:t.progress;
    $('calRest').dataset.complete=['rest_done','active','complete'].includes(t.calibration);
    $('calActive').dataset.complete=t.calibration==='complete';
    $('liveEnv').textContent=`CH1 ${t.env[0].toFixed(0)} / CH2 ${t.env[1].toFixed(0)} ADC · 팔꿈치 ${t.angle===null?'—':t.angle.toFixed(0)}°`;
    const collecting=['rest','active'].includes(t.calibration);
    $('calRest').disabled=pending || !t.fresh || collecting;
    $('calActive').disabled=pending || !t.fresh || t.calibration!=='rest_done';
    $('closeSettings').disabled=pending || collecting;
    $('disconnectDevices').disabled=pending || !t.connected;
    $('connectDevices').disabled=pending || collecting;
    if(!t.connected)$('cameraPreview').hidden=true;
    if(t.connected && $('gameSettings').open && !previewPending) {
      previewPending=true;
      $('cameraPreview').src=`/api/camera.jpg?t=${Date.now()}`;
    }
  }
  $('cameraPreview').onload=()=>{previewPending=false;$('cameraPreview').hidden=false;};
  $('cameraPreview').onerror=()=>{previewPending=false;$('cameraPreview').hidden=true;};
  $('sessionCameraPreview').onload=()=>{sessionPreviewPending=false;$('sessionCameraPreview').hidden=false;};
  $('sessionCameraPreview').onerror=()=>{sessionPreviewPending=false;$('sessionCameraPreview').hidden=true;};
  async function run(fn) {
    if(pending || isBusy())return;
    revision++;
    pending=true; $('settingsError').textContent='';
    try { await fn(); }
    catch(error){$('settingsError').textContent=error.message;$('settingsError').focus({preventScroll:false});}
    finally {pending=false; if(lastLive)update(lastLive);}
  }
  async function refreshPorts() {
    const data=await request('/api/devices');
    const previous=$('serialPort').value || savedPort;
    $('serialPort').replaceChildren(...data.ports.map(p=>{
      const o=document.createElement('option');o.value=p.device;o.textContent=`${p.device} · ${p.description}`;return o;
    }));
    if(!data.ports.length){const o=document.createElement('option');o.value='';o.textContent='연결된 COM 장치 없음';$('serialPort').append(o);}
    if(data.ports.some(p=>p.device===previous))$('serialPort').value=previous;
    if(data.error)$('settingsError').textContent=data.error;
  }
  $('openSettings').onclick=()=>run(async()=>{
    if(getState()?.mode==='playing')setState(await request('/api/control',{action:'pause'}));
    $('gameSettings').showModal();
    $('inputMode').value=getState()?.source || 'replay';
    await refreshPorts();
    const live=await request('/api/live/state');
    if(live.telemetry.connected)restore(live.settings);
    update(live);
  });
  $('refreshPorts').onclick=()=>run(refreshPorts);
  $('connectDevices').onclick=()=>run(async()=>{
    if($('inputMode').value!=='live')throw new Error('입력 모드를 실시간으로 선택하세요.');
    const settings={port:$('serialPort').value,baud:460800,camera:Number($('cameraIndex').value),arm:$('exerciseArm').value,
      emg_channel:Number($('emgChannel').value),goal:Number($('settingsGoal').value),activation:Number($('activation').value),min_duration:.6,max_duration:12};
    setState(await request('/api/settings',{mode:'live'}));
    setState(await request('/api/live/control',{action:'connect',settings}));
  });
  $('disconnectDevices').onclick=()=>run(async()=>{setState(await request('/api/live/control',{action:'disconnect'}));});
  for(const [id,phase] of [['calRest','rest'],['calActive','active']]) $(id).onclick=()=>run(async()=>{
    setState(await request('/api/live/control',{action:'calibrate',phase}));
  });
  $('closeSettings').onclick=()=>run(async()=>{
    const mode=$('inputMode').value;
    if(mode==='live') {
      const live=await request('/api/live/state');
      if(!live.telemetry.ready)throw new Error('장치를 연결하고 안정·수축 보정을 완료하세요.');
      if(live.settings.camera!==Number($('cameraIndex').value) || live.settings.port!==$('serialPort').value ||
         live.settings.arm!==$('exerciseArm').value || live.settings.emg_channel!==Number($('emgChannel').value) ||
         live.settings.activation!==Number($('activation').value) || live.settings.goal!==Number($('settingsGoal').value))
        throw new Error('설정이 바뀌었습니다. 다시 연결하고 초기 보정하세요.');
    }
    setState(await request('/api/settings',{mode}));
    $('gameSettings').close();
  });
  $('gameSettings').addEventListener('cancel',event=>{if(pending)event.preventDefault();});
  $('cancelSettings').onclick=()=>{if(!pending)$('gameSettings').close();};
  async function poll() {
    if(stopped)return;
    if(!pending && !loading && !isBusy() && getState()?.source==='live') {
      const requestedRevision=revision;
      loading=true;
      try {const state=await request('/api/state'); if(requestedRevision===revision && !pending && !isBusy()){setState(state);update(state);}}
      catch(error){showError(`센서 서버 연결 확인: ${error.message}`);}
      finally {loading=false;}
    }
    setTimeout(poll,150);
  }
  window.addEventListener('pagehide',()=>{stopped=true;});
  poll();
  function restore(settings) {
    savedPort=settings.port;
    $('cameraIndex').value=settings.camera; $('exerciseArm').value=settings.arm;
    $('emgChannel').value=settings.emg_channel; $('settingsGoal').value=settings.goal; $('activation').value=settings.activation;
  }
  return {update,restore};
}

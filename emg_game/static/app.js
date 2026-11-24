"use strict";
import {setupSettings} from './settings.js';
const $ = id => document.getElementById(id);
const arena = $("arena"), ctx = arena.getContext("2d"), graph = $("graph"), gc = graph.getContext("2d");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const UI_VERSION="rehab-quest-v27";
let state = null, token = null, busy = false, elapsed = 0, lastFrame = 0, pulse = 0, lastAngle = 155, errorTimer;
let stage = null;
let assetsReady = false, rendererFault = false;
let settingsUI=null;
const modes = {ready:"준비", playing:"진행 중", paused:"일시정지", complete:"목표 달성", exhausted:"재생 완료"};
const fmt = n => Number(n).toFixed(1), pct = n => `${Math.round(n * 100)}%`;
const clock = seconds => `${String(Math.floor(seconds / 60)).padStart(2,"0")}:${String(Math.floor(seconds % 60)).padStart(2,"0")}`;

async function request(path, body) {
  const response = await fetch(path, body === undefined ? {} : {method:"POST", headers:{"Content-Type":"application/json","X-Quest-Token":token}, body:JSON.stringify(body)});
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `서버 응답 ${response.status}`);
  return value;
}
function showError(message,persistent=false) { $("error").textContent=message; $("error").hidden=false; clearTimeout(errorTimer); if(!persistent)errorTimer=setTimeout(()=>$("error").hidden=true,6500); }
function setState(next) {
  const reconfigured=!state || state.source!==next.source || state.generation!==next.generation;
  if (reconfigured || state.cursor!==next.cursor) elapsed=0;
  if (state && next.generation===state.generation && next.cursor>state.cursor) pulse=1;
  if (state && reconfigured) { pulse=0; lastAngle=155; }
  state=next;
  document.body.dataset.state=next.mode;
  document.body.dataset.source=next.source;
  settingsUI?.update(next);
  if(reconfigured){$("goal").value=next.goal;stage.reset();}
  updateHud();
}
async function action(name, extra={}) {
  if (busy || !state) return;
  busy=true; updateButtons();
  try { setState(await request("/api/control", {action:name,...extra})); }
  catch (error) { showError(error.message); try { setState(await request("/api/state")); } catch (_) { $("connection").textContent="연결 확인 필요"; } }
  finally { busy=false; updateButtons(); if(rendererFault && state?.mode==="playing" && name!=="pause")action("pause"); }
}
function updateButtons() {
  const playing=state?.mode==="playing", ended=["complete","exhausted"].includes(state?.mode);
  $("start").disabled=busy || !state || !assetsReady || rendererFault || playing || ended;
  if(state?.source==='live' && !state.telemetry.ready)$("start").disabled=true;
  $("start").textContent=state?.mode==="paused" ? "이어서 재생" : "재생 시작";
  if(state?.source==='live')$("start").textContent=state?.mode==="paused" ? "이어서 운동" : "운동 시작";
  $("pause").disabled=busy || (!playing && !state?.telemetry?.auto_resume);
  $("reset").disabled=busy || !state;
  $("step").disabled=busy || !state || !assetsReady || rendererFault || playing || ended;
  if(state?.source==='live')$("step").disabled=true;
  $("apply").disabled=busy || !state || playing;
  $("person").disabled=busy || !state || playing;
  if(state?.source==='live')$("person").disabled=true;
  $("goal").disabled=busy || playing;
  $("again").disabled=busy;
  $("openSettings").disabled=busy || !state;
}
function branchBadge(id, value) {
  $(id).textContent=value===null ? "판정 불가" : value===undefined ? "대기" : value===1 ? "유효" : "무효";
  $(id).className=`branch-value ${value===undefined ? "" : value===1 ? "valid" : "invalid"}`;
}
function updateHud() {
  if (!state) return;
  $("stateBadge").textContent=modes[state.mode];
  if(state.telemetry?.auto_resume)$("stateBadge").textContent='인식 대기 · 자동 재개';
  $("validCount").textContent=state.valid_count;
  $("goalCount").textContent=`/ ${state.goal}`;
  $("arenaCount").textContent=String(state.valid_count).padStart(2,"0");
  $("arenaGoal").textContent=`/ ${String(state.goal).padStart(2,"0")}`;
  $("progress").style.width=pct(Math.min(1,state.valid_count/state.goal));
  $("questHint").textContent=state.mode==="complete" ? "퀘스트 완료" : `목표까지 ${Math.max(0,state.goal-state.valid_count)}회`;
  $("invalidCount").textContent=state.invalid_count;
  $("repetitionLabel").textContent=`${state.person} · ${Math.min(state.cursor+1,state.event_count)} / ${state.event_count}`;
  $("sourceHint").textContent=`테스트 ${state.event_count}회 · 보정 기록 제외 · 설정 변경 시 진행 초기화`;
  const live=state.source==='live';
  $('recordField').hidden=live;$('speedField').hidden=live;
  $('controlsTitle').textContent=live?'목표 설정':'기록과 목표 설정';
  $("inputModeLabel").textContent=live?'실시간 운동':'기록 재생';
  $("connection").textContent=live?(state.telemetry.fresh?'캠 · EMG 연결됨':'신호 확인 필요'):'기록 연결됨';
  $("decisionTitle").textContent=live?'내 보정 기준':'반복 판정';
  $("decisionHint").textContent=live?'보정한 신호와 가동 범위·몸통·상완 기준을 함께 확인합니다.':'근전도와 자세가 모두 유효해야 횟수가 올라갑니다.';
  if(live) {
    const input=state.telemetry;
    $("repetitionLabel").textContent=`실시간 · 완료 ${state.cursor}회 · 취소 ${input.cancelled_count}회`;
    if(state.mode==="playing" && !input.pose_fresh) {
      $("questHint").textContent="자세 신호 복구 대기 중";
    } else if(input.waiting_for_extension && input.angle!==null && input.angle<input.extension_angle) {
      $("questHint").textContent=`팔을 더 펴세요 · 현재 ${Math.round(input.angle)}° / 기준 ${Math.ceil(input.extension_angle)}°`;
    }
  }
  if(live)$("sourceHint").textContent='장치 변경·재연결 후 초기 보정이 필요합니다.';
  $("completion").hidden=!["complete","exhausted"].includes(state.mode) || (state.mode==="complete" && pulse>.1 && !reduced);
  $("completeTitle").textContent=state.mode==="complete" ? "목표 달성!" : "기록 재생 완료";
  $("completion").querySelector("span").textContent=state.mode==="complete" ? "세트 완료" : "기록 확인 완료";
  $("streak").textContent=state.streak;$("bestStreak").textContent=state.best_streak;
  $("progressTrack").setAttribute("aria-valuemax",state.goal);
  $("progressTrack").setAttribute("aria-valuenow",state.valid_count);
  $("completeText").textContent=`유효 ${state.valid_count}회로 목표를 채웠습니다. 무효 ${state.invalid_count}회는 횟수에 포함하지 않았습니다.`;
  const latest=state.history.at(-1);
  branchBadge("emgVerdict",latest?.emg_valid); branchBadge("poseVerdict",latest?.pose_valid);
  if (latest) {
    $("verdict").textContent=latest.valid===null ? "판정 불가" : latest.valid ? "유효 반복 +1" : "횟수에 포함하지 않았어요";
    $("verdictDetail").textContent=latest.valid ? "근전도와 자세가 모두 유효합니다." :
      latest.emg_valid===0 && latest.pose_valid===0 ? "근전도와 자세를 함께 확인하세요." : latest.emg_valid===0 ? "근전도 기준을 통과하지 못했습니다." : "자세 기준을 통과하지 못했습니다.";
    if(live)$("verdictDetail").textContent=latest.valid===null?'입력 품질을 확인하세요. 이 반복은 점수에 포함하지 않습니다.':state.ai?.mode==='ai'?'연구용 개인 Ridge+RLS의 두 분기 AND 결과입니다.':latest.valid?'EMG 활성과 자세 보정 기준을 모두 통과했습니다.':'EMG 활성 또는 자세·동작 시간 기준을 통과하지 못했습니다.';
    if(live && state.ai?.role==='calibration' && state.ai?.mode!=='rules') {
      $("verdict").textContent='보정 반복 수집 · 점수 없음';
      $("verdictDetail").textContent='운동을 멈춘 뒤 설정 화면에서 검토자가 라벨을 확정하세요.';
    }
    const scale1=Math.max(1,...state.history.map(e=>e.rms1)), scale2=Math.max(1,...state.history.map(e=>e.rms2));
    $("rms1").textContent=fmt(latest.rms1); $("rms2").textContent=fmt(latest.rms2);
    $("rmsBar1").style.width=pct(latest.rms1/scale1); $("rmsBar2").style.width=pct(latest.rms2/scale2);
  } else {
    $("verdict").textContent="동작을 준비하세요"; $("verdictDetail").textContent="재생을 시작하면 기록 속 동작에 맞춰 진행됩니다.";
    $("rms1").textContent="—"; $("rms2").textContent="—"; $("rmsBar1").style.width="0%"; $("rmsBar2").style.width="0%";
    if(live)$("verdictDetail").textContent=state.telemetry.ready?'팔을 편 상태에서 게임을 시작하세요.':'게임 설정에서 장치 연결과 초기 보정을 완료하세요.';
  }
  if (state.mode==="exhausted") { $("completeText").textContent=`유효 ${state.valid_count}회 / 목표 ${state.goal}회. 목표를 바꾸거나 다른 기록으로 도전하세요.`; $("verdict").textContent="선택한 기록의 끝입니다."; $("verdictDetail").textContent="목표를 낮추거나 다른 대상 기록으로 새 퀘스트를 시작하세요."; }
  if(live && state.telemetry.last_cancel) {
    $("verdict").textContent="반복 취소";
    $("verdictDetail").textContent=state.telemetry.last_cancel;
  }
  $("graphEmpty").hidden=state.history.length>0;
  const log=$("log"); log.replaceChildren();
  if (!state.history.length) { const tr=document.createElement("tr"), td=document.createElement("td"); td.colSpan=5; td.className="empty"; td.textContent="아직 완료한 반복이 없습니다."; tr.append(td); log.append(tr); }
  else [...state.history].reverse().forEach(event=>{
    const tr=document.createElement("tr");
    [event.attempt_id.split("-SET").at(-1),event.emg_valid,event.pose_valid,event.valid,event.reference_valid].forEach((value,i)=>{
      const td=document.createElement("td"); td.textContent=i===0 ? value : value===null ? "—" : value===1 ? "유효" : "무효";
      if(i>0)td.className=value===1 ? "valid-text" : "invalid-text";
      tr.append(td);
    }); log.append(tr);
  });
  updateButtons();
}
function fit(canvas) {
  const box=canvas.getBoundingClientRect(), dpr=Math.min(devicePixelRatio||1,2);
  const w=Math.round(box.width*dpr), h=Math.round(box.height*dpr);
  if(canvas.width!==w || canvas.height!==h) { canvas.width=w; canvas.height=h; }
  canvas.getContext("2d").setTransform(dpr,0,0,dpr,0,0);
  return box;
}
function angleAt(event, seconds) {
  if(!event?.angles.length)return null;
  const points=event.angles;
  if(seconds<points[0][0])return points[0][0]-seconds<.25 ? points[0][1] : null;
  for(let i=1;i<points.length;i++) if(seconds<=points[i][0]) {
    const [a,x]=points[i-1], [b,y]=points[i];
    return b-a>.25 ? null : x+(y-x)*(seconds-a)/(b-a);
  }
  return seconds-points.at(-1)[0]<.25 ? points.at(-1)[1] : null;
}
function circle(context,x,y,r,color) {context.fillStyle=color;context.beginPath();context.arc(x,y,r,0,Math.PI*2);context.fill();}
function drawArena(now) {
  const {width:w,height:h}=fit(arena);
  const angle=state?.source==='live'?state.telemetry.angle:angleAt(state?.current,elapsed);
  if(angle!==null)lastAngle=angle;
  $("angleLabel").textContent=angle===null ? "—°" : `${Math.round(angle)}°`;
  stage.draw(ctx,w,h,{progress:state?Math.min(1,state.valid_count/state.goal):0,
    pulse,valid:state?.history.at(-1)?.valid===1,angle:angle===null?null:lastAngle,
    mode:state?.mode||"ready",now,reduced});
}
function drawGraph() {
  const {width:w,height:h}=fit(graph); gc.clearRect(0,0,w,h);gc.strokeStyle="#394650";gc.lineWidth=1;
  for(let i=1;i<4;i++){gc.beginPath();gc.moveTo(18,h*i/4);gc.lineTo(w-18,h*i/4);gc.stroke();}
  const history=state?.history||[];
  [["rms1","#87abc4"],["rms2","#ca9692"]].forEach(([key,color])=>{
    const max=Math.max(1,...history.map(v=>v[key]));gc.strokeStyle=color;gc.lineWidth=2;gc.beginPath();
    history.forEach((v,i)=>{const x=22+i/15*(w-44),y=h-12-v[key]/max*(h-22);if(i)gc.lineTo(x,y);else gc.moveTo(x,y);});gc.stroke();
    history.forEach((v,i)=>circle(gc,22+i/15*(w-44),h-12-v[key]/max*(h-22),2.5,color));
  });
}
function loop(now) {
  const dt=lastFrame ? Math.min(.1,(now-lastFrame)/1000) : 0;lastFrame=now;
  if(!rendererFault && state?.mode==="playing" && !busy && state.current) {
    elapsed=Math.min(state.current.duration_s,elapsed+dt*Number($("speed").value));
    if(elapsed>=state.current.duration_s)action("advance",{expected_cursor:state.cursor,generation:state.generation});
  }
  pulse=Math.max(0,pulse-dt);
  if(state?.mode==="complete")$("completion").hidden=!reduced && pulse>.1;
  $("clock").textContent=clock((state?.elapsed_s||0)+elapsed);
  try {
    if(!rendererFault)drawArena(now);
    drawGraph();
  } catch(error) {
    rendererFault=true;updateButtons();
    showError(`경기장 표시 오류: ${error.message}. 서버를 다시 실행하고 새로고침하세요.`,true);
    if(state?.mode==="playing")action("pause");
  }
  requestAnimationFrame(loop);
}
$("start").onclick=()=>action("start");$("pause").onclick=()=>action("pause");
$("reset").onclick=()=>action("reset");$("again").onclick=()=>action("reset");
$("step").onclick=()=>action("step",{expected_cursor:state.cursor,generation:state.generation});
$("apply").onclick=()=>{
  const goal=Number($("goal").value);
  if(!Number.isInteger(goal)||goal<1||goal>50)return showError("목표 횟수는 1–50 사이의 정수로 입력하세요.");
  action("configure",{group:$("person").value,goal});
};
document.addEventListener("visibilitychange",()=>{if(document.hidden && state?.mode==="playing")action("pause");});
document.addEventListener("keydown",event=>{
  if(event.code!=="Space" || event.repeat || /INPUT|SELECT|BUTTON|TEXTAREA/.test(event.target.tagName) || event.target.isContentEditable || !state)return;
  event.preventDefault();
  if(state.mode==="playing")action("pause");
  else if(assetsReady && !rendererFault && ["ready","paused"].includes(state.mode))action("start");
});
async function boot() {
  try {
    const data=await request("/api/bootstrap");token=data.token;
    if(data.ui_version!==UI_VERSION)throw new Error("이전 버전 서버에 연결되어 있습니다. 서버를 종료하고 최신 시작 스크립트로 다시 실행하세요. 다른 포트로 실행했다면 새 주소로 접속하세요.");
    const {QuestArena}=await import('./arena3d.mjs');
    stage=new QuestArena($("arena3d"));const missing=await stage.ready;assetsReady=true;
    $("assetStatus").textContent=missing.length?"3D 준비 완료 · 아레나 배경 누락":"3D 경기 화면 준비 완료";
    $("person").replaceChildren(...data.participants.map(p=>{const option=document.createElement("option");option.value=p.group;option.textContent=`${p.group} · ${p.name} (${p.event_count}회)`;return option;}));
    $("person").value=data.state.group;$("goal").value=data.state.goal;
    settingsUI=setupSettings({request,setState,getState:()=>state,showError,isBusy:()=>busy});
    settingsUI.restore(data.settings);
    setState(data.state);
  } catch(error) {
    rendererFault=true;updateButtons();
    showError(`3D 화면 준비 실패: ${error.message}. 최신 서버와 브라우저의 WebGL2·하드웨어 가속 설정을 확인하세요.`,true);
    $("connection").textContent="3D·서버 확인 필요";$("assetStatus").textContent="3D 초기화 실패";
  }
  requestAnimationFrame(loop);
}
boot();

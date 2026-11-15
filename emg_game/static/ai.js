export function setupAI({request, setState, showError}) {
  const $=id=>document.getElementById(id);
  let pending=false, session=null;
  async function run(payload) {
    if(pending)return;
    pending=true;
    try { setState(await request('/api/ai/control',payload)); }
    catch(error){showError(error.message,true);$('aiStatus').textContent=error.message;}
    finally {pending=false;}
  }
  $('aiApply').onclick=()=>run({action:'configure',settings:{mode:$('aiMode').value,role:$('aiRole').value,
    user:$('aiUser').value,channel_confirmed:$('aiChannels').checked,research_acknowledged:$('aiResearch').checked}});
  $('aiNew').onclick=()=>run({action:'new',user:$('aiUser').value});
  $('aiFinalize').onclick=()=>run({action:'finalize'});
  $('aiFreeze').onclick=()=>run({action:'freeze'});
  $('aiClear').onclick=()=>run({action:'clear'});
  $('aiSave').onclick=()=>run({action:'save'});
  $('aiRestore').onclick=()=>run({action:'restore',session:$('aiSession').value.trim(),user:$('aiUser').value.trim()});
  function update(state) {
    const ai=state.ai;
    if(!ai)return;
    if(session!==ai.session){session=ai.session;$('aiUser').value=ai.user;$('aiMode').value=ai.mode;$('aiRole').value=ai.role;}
    const modes={rules:'기존 규칙',shadow:'AI 그림자 평가 · 점수는 기존 규칙',ai:'AI 평가 · 점수는 개인 Ridge+RLS'};
    $('aiStatus').textContent=ai.error?`모델 준비 필요: ${ai.error}`:
      `${modes[ai.mode]} / ${ai.role==='calibration'?'보정 수집 · 점수 없음':'평가 수집'} / ${ai.personal_ready?'개인 모델 고정됨':'공통 모델'}\n연구용 · 실제 동기화 및 독립 성능 검증 전`;
    $('aiDecisionStatus').textContent=modes[ai.mode]+(ai.mode==='rules'?'':' · 연구용');
    $('aiCurrentSession').textContent=`세션 ${ai.session}`;
    $('aiFreeze').disabled=pending || ai.personal_ready;
    $('aiFinalize').disabled=pending || ai.finalized;
    if(ai.personal_ready)$('aiRole').value='evaluation';
    const list=$('aiLabels');
    if(document.activeElement?.closest('#aiLabels'))return;
    list.replaceChildren();
    for(const row of ai.records.slice().reverse()){
      const line=document.createElement('div');line.className='ai-label-row';
      const label=document.createElement('label');label.textContent=`${row.role==='calibration'?'보정':'평가'} · ${row.id} ${row.reason?'· 판정 불가: '+row.reason:''}`;
      const select=document.createElement('select');select.setAttribute('aria-label',`${row.id} 검토 라벨`);
      for(const [value,text] of [['-1','보류'],['1','유효'],['0','무효']]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);}
      select.value=String(row.review?.label??-1);select.disabled=ai.finalized || ai.frozen_ids.includes(row.id);
      select.onchange=()=>run({action:'review',id:row.id,label:Number(select.value),reviewer:$('aiReviewer').value});
      label.append(select);line.append(label);list.append(line);
    }
    const summary=ai.report;
    const format=value=>value===null?'—':`${(100*value).toFixed(1)}%`;
    $('aiReport').textContent=['rules','ridge','rls'].map(key=>`${key}: ${summary[key].classified}/${summary[key].total}회 · 정확도 ${format(summary[key].accuracy)} · 판정 불가 ${summary[key].abstentions}회`).join('\n');
  }
  return {update};
}

'use strict';
const API='/api/v1';
const titles={overview:'Panoramica',dsp:'DSP Engine',devices:'Patchbay & I/O',profiles:'Profili',components:'Component Manager',advisor:'Hardware Advisor',lab:'AudioLab',system:'System',tests:'Test & Qualifica',virtual:'Virtual DAC Lab'};
const cache={profiles:null,config:null,status:null,capabilities:null,telemetry:null,components:null,advisor:null,safety:null,devices:null,patchbay:null};
let apiReachable=false;
let pendingLiveControl=null;
let dspFormDirty=false;
let cpuSchedulerFormDirty=false;
let captureDeviceDirty=false;
let playbackDeviceDirty=false;
let lastFirOutputMode='pcm';
let previousPathMode='fir';
let selectedPipelineNode='input';
let simulationInfo={enabled:false,engine_actions_blocked:false};
let refreshInFlight=false;
let refreshRequested=false;
const $=id=>document.getElementById(id);
const val=x=>(x&&typeof x==='object'&&'value'in x)?x.value:x;
const fmt=(x,unit='')=>{const v=val(x);return v===null||v===undefined||v===''?'N/D':`${v}${unit?' '+unit:''}`};
const set=(id,value)=>{const e=$(id);if(e)e.textContent=value===null||value===undefined||value===''?'N/D':String(value)};
async function get(path){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),3500);try{const r=await fetch(API+path,{cache:'no-store',signal:controller.signal});const raw=await r.text();let data={};try{data=raw?JSON.parse(raw):{};}catch{throw new Error(`Risposta non JSON da ${path}`);}if(!r.ok)throw new Error(data.error||`HTTP ${r.status}`);return data;}catch(e){if(e.name==='AbortError')throw new Error(`Timeout API ${path}`);throw e;}finally{clearTimeout(timer);}}
async function post(path,payload={}){const r=await fetch(API+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await r.json();if(!r.ok){hudNotify('block','api-error-'+path,'Operazione rifiutata',data.error||data.detail||('HTTP '+r.status),'POST '+path+' · HTTP '+r.status+(data.safety?.blockers?.length?' · Blocchi: '+data.safety.blockers.join(' · '):''));const brokerReason=(typeof data.stderr==='string'&&data.stderr.trim())?data.stderr.trim().split('\n').pop().replace(/^chronaura-2\.3-ctl:\s*/,''):'';const safetyBlockers=Array.isArray(data.safety?.blockers)?data.safety.blockers:[];const safetyReason=safetyBlockers.join(' · ');const detail=data.detail&&data.detail!==data.error?`: ${data.detail}`:'';const err=new Error(data.error||brokerReason||safetyReason||data.detail||`HTTP ${r.status}`);err.message=`${err.message}${detail}`;if(safetyBlockers.length)err.message=`${err.message} Blocchi: ${safetyReason}`;err.status=r.status;err.data=data;throw err;}return data}
async function put(path,payload={}){const r=await fetch(API+path,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await r.json();if(!r.ok){hudNotify('block','api-error-'+path,'Operazione rifiutata',data.error||data.detail||('HTTP '+r.status),'PUT '+path+' · HTTP '+r.status);throw new Error(data.error||data.detail||`HTTP ${r.status}`);}return data}
async function developerPost(path,payload={}){const token=$('developer-token')?.value||'';const r=await fetch(API+path,{method:'POST',headers:{'Content-Type':'application/json','X-ChronAura-Developer-Token':token},body:JSON.stringify(payload)});const data=await r.json();if(!r.ok){hudNotify('block','api-error-'+path,'Operazione rifiutata',data.error||data.detail||('HTTP '+r.status),'POST '+path+' · HTTP '+r.status);throw new Error(data.error||data.detail||`HTTP ${r.status}`);}return data}
function addOption(select,value,label){if(!select||[...select.options].some(o=>o.value===value))return;const o=document.createElement('option');o.value=value;o.textContent=label;select.appendChild(o)}
// GUI-03: HUD globale additive; non altera throw/bindings esistenti.
function hudNotify(severity,id,title,hint,detail){try{window.ChronauraHud?.setPersistent(id,{severity,title,hint,detail});const worst=window.ChronauraHud?.worstSeverity();if(worst){for(const dotId of ['side-dot','status-badge-dot']){const d=$(dotId);if(d)d.dataset.severity=worst;}}}catch(_){}}
function hudChecklist(){try{window.ChronauraHud?.renderChecklist({api:apiReachable,safety:cache.safety,engineConnected:!!cache.status?.connected,simulation:simulationInfo.enabled===true});}catch(_){}}
window.addEventListener('chronaura-hud-retry',()=>{refresh();});
function stateDot(apiOk,engineOk=false){$('side-dot').className='dot'+(apiOk?(engineOk?'':' off'):' error');$('side-state').textContent=!apiOk?'Studio non raggiungibile':engineOk?'Engine collegato':'Studio raggiungibile';$('side-note').textContent=!apiOk?'Verificare che Studio sia raggiungibile sulla rete locale':engineOk?'API e runtime engine disponibili':'API online · engine non collegato';$('api-pill').textContent=!apiOk?'● API NON RAGGIUNGIBILE':engineOk?'● ENGINE CONNESSO':'● API ONLINE · ENGINE OFFLINE';$('api-pill').className='pill '+(!apiOk?'demo':'');const badge=$('status-badge-dot');if(badge)badge.className='dot'+(apiOk?(engineOk?'':' off'):' error');window.ChronauraPlayerHome?.syncBadge?.();}
function renderSimulation(info){
 simulationInfo=info||{enabled:false,engine_actions_blocked:false};
 const enabled=simulationInfo.enabled===true;
 document.body.classList.toggle('simulation-mode',enabled);
 const pcmDirectOption=$('path-mode')?.querySelector('option[value="pcm_direct"]');
 if(pcmDirectOption)pcmDirectOption.disabled=!enabled;
 const toggle=$('simulation-toggle'),pill=$('simulation-pill');
 if(toggle){toggle.textContent=enabled?'Esci dai test virtuali':'Attiva test virtuale';toggle.setAttribute('aria-pressed',String(enabled));toggle.disabled=false;}
 if(pill){pill.textContent=enabled?'● SIMULAZIONE ON · CONFIGURAZIONE ISOLATA':'SIMULAZIONE OFF';pill.className='pill simulation-pill '+(enabled?'active':'');}
 for(const id of ['engine-start-top','engine-stop-top','engine-apply']){
   const control=$(id);if(control){control.disabled=enabled||(id.includes('start')?!(cache.safety?.can_start):false);control.title=enabled?'Bloccato: modalità test virtuale attiva':'';}
 }
  const inputLabel=$('capture-endpoint-label'),outputLabel=$('playback-endpoint-label');
  if(inputLabel)inputLabel.textContent=enabled?'Ingresso virtuale disponibile':'Ingresso audio disponibile';
  if(outputLabel)outputLabel.textContent=enabled?'Uscita virtuale disponibile':'Uscita audio disponibile';
  for(const id of ['simulation-input-note','simulation-output-note']){const note=$(id);if(note)note.hidden=!enabled;}
  const headerNote=$('simulation-header-note');if(headerNote)headerNote.hidden=!enabled;
  window.ChronauraHud?.syncSimulation(enabled);hudChecklist();
 }
 function testNode(tag,cls,text){const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=String(text);return node;}
 function testStateLabel(state){
  const labels={RUNNING:'IN CORSO',STALE:'STATO NON AGGIORNATO',PASS:'PASS · OSSERVATO',FAIL:'FAIL',BLOCKED:'BLOCCATO',INTERRUPTED:'INTERROTTO',NOT_RUN:'NOT RUN',NOT_IMPLEMENTED:'DA IMPLEMENTARE',PARTIAL:'PARZIALE'};
  return labels[state]||state||'N/D';
 }
 function testStatusClass(state){
  if(state==='PASS')return 'ok';
  if(state==='RUNNING')return 'running';
  if(['FAIL','BLOCKED'].includes(state))return 'bad';
  if(['NOT_RUN','NOT_IMPLEMENTED','PARTIAL','INTERRUPTED','STALE'].includes(state))return 'warn';
  return 'neutral';
 }
 function renderTestRuns(rows,host,emptyText){
  host.replaceChildren();
  if(!rows.length){host.append(testNode('p','mutedline',emptyText));return;}
  for(const run of rows){
   const item=testNode('div','test-run');
   const info=testNode('div','test-run-info');
   info.append(testNode('b','',run.name||run.test_id||'Test'));
   const progress=run.progress||{};
   const progressText=progress.phase_total!==null&&progress.phase_total!==undefined
    ?`${progress.phase_completed||0}/${progress.phase_total} · ${progress.phase_passed||0} PASS · ${progress.phase_failed||0} FAIL`
    :progress.completed?`${progress.completed} casi osservati · ${progress.passed_total||0} PASS · ${progress.failed_total||0} FAIL`
    :run.state==='RUNNING'?'Avvio / suite in esecuzione':'Esito processo disponibile; dettaglio casi non esposto dal runner';
   info.append(testNode('small','',`${run.area||'Suite'} · ${run.host_platform||'host non registrato'} · ${progressText}`));
   if(progress.current_phase)info.append(testNode('small','','Fase: '+progress.current_phase));
   if(progress.current_case)info.append(testNode('small','',`Ultimo caso: ${progress.current_case} · ${testStateLabel(progress.current_case_state)}`));
   if(run.summary)info.append(testNode('small','',run.summary));
   const badge=testNode('span',`test-state ${testStatusClass(run.state)}`,testStateLabel(run.state));
   item.append(info,badge);host.append(item);
  }
 }
 function renderTestCatalog(data){
  const catalog=$('test-catalog'),activeRuns=data.active_runs||[],recent=data.recent_runs||[];
  const byTest=new Map();
  for(const run of recent)if(!byTest.has(run.test_id))byTest.set(run.test_id,run);
  catalog.replaceChildren();
  const table=testNode('div','test-catalog-table');
  const header=testNode('div','test-catalog-row test-catalog-header');
  for(const label of ['Test / gate','Area · livello','Stato più recente','Evidenza / ambito'])header.append(testNode('b','',label));
  table.append(header);
  for(const test of (data.catalog||[])){
   const live=activeRuns.find(run=>run.test_id===test.id);
   const latest=byTest.get(test.id);
   const state=live?'RUNNING':latest?.state||test.reported_status;
   const result=live?'In esecuzione':latest?.summary||latest?.finished_at||test.reported_result||testStateLabel(test.reported_status);
   const evidenceDate=test.evidence_date||data.evidence_date||'data N/D';
   const evidenceHost=test.evidence_host||data.evidence_host||'host N/D';
   const evidence=test.reported_status==='PASS'
    ?`PASS riportato · ${test.reported_result||'PASS'} · ${evidenceDate} · ${evidenceHost}`
    :test.reported_status==='NOT_RUN'?'NOT RUN nel report consultato'
    :test.reported_status==='NOT_IMPLEMENTED'?'Funzione non implementata'
    :test.reported_status==='PARTIAL'?'Implementazione / qualifica parziale':test.reported_result||'N/D';
   const row=testNode('div','test-catalog-row');
   row.append(testNode('b','',test.name||test.id));
   row.append(testNode('span','',`${test.area||'N/D'} · ${test.stage||'N/D'}`));
   const stateLabel=!live&&!latest&&test.reported_status==='PASS'?'PASS · RIPORTATO':testStateLabel(state);
   row.append(testNode('span',`test-state ${testStatusClass(state)}`,`${stateLabel}${latest&&!live?' · nuova esecuzione':''}`));
   row.append(testNode('span','test-evidence',`${result} · ${test.scope||''}`));
   table.append(row);
  }
  catalog.append(table);
 }
 function renderTestObserver(data){
  const active=data.active_runs||[],recent=data.recent_runs||[],catalog=data.catalog||[];
  const liveCount=active.filter(run=>run.state==='RUNNING').length;
  const staleCount=active.length-liveCount;
  $('test-active-count').textContent=String(liveCount);
  const latest=recent[0];
  $('test-last-state').textContent=latest?testStateLabel(latest.state):'N/D';
  $('test-last-name').textContent=latest?`${latest.name} · ${latest.finished_at||latest.started_at}`:'Nessuna esecuzione osservata';
  $('test-reported-pass').textContent=String(catalog.filter(test=>test.reported_status==='PASS').length);
  $('test-open-count').textContent=String(catalog.filter(test=>['NOT_RUN','NOT_IMPLEMENTED','PARTIAL'].includes(test.reported_status)).length);
  $('test-observer-state').textContent=liveCount?`${liveCount} IN CORSO`:staleCount?'STATO DA VERIFICARE':'SOLO LETTURA';
  $('test-evidence-source').textContent=`${data.evidence_source||'Catalogo'} · ${data.evidence_host||'host N/D'}`;
  renderTestRuns(active,$('test-active-runs'),'Nessun test in corso.');
  renderTestRuns(recent.slice(0,12),$('test-recent-runs'),'Nessuna esecuzione osservata dai task tracciati.');
  renderTestCatalog(data);
  const issue=$('test-observer-error');
  issue.hidden=!(data.issues||[]).length;
  issue.textContent=(data.issues||[]).join(' ');
  $('test-observer-updated').textContent=`Ultimo aggiornamento: ${data.updated_at||'N/D'} · report storici e run locali restano distinti.`;
 }
 async function refreshTestObserver(){
  try{renderTestObserver(await get('/test-observer'));}
  catch(error){$('test-observer-state').textContent='DATI NON DISPONIBILI';$('test-observer-error').hidden=false;$('test-observer-error').textContent=`Test Observer non raggiungibile: ${error.message}`;}
 }
async function toggleSimulation(){
 const toggle=$('simulation-toggle');if(toggle)toggle.disabled=true;
 try{
   const enabled=!simulationInfo.enabled;
   const result=await put('/simulation',{enabled});
   renderSimulation({enabled:result.simulation?.enabled===true,engine_actions_blocked:result.engine_actions_blocked===true});
   const msg=$('staged-msg');if(msg)msg.textContent=enabled?'Sandbox attivo: ingressi, uscite e DSP sono virtuali; nessuna modifica alla configurazione reale.':'Sandbox disattivato: ritorno alla configurazione reale, che non è stata modificata dai test.';
   dspFormDirty=false;captureDeviceDirty=false;playbackDeviceDirty=false;
   await refresh();
 }catch(e){const msg=$('staged-msg')||$('side-note');if(msg)msg.textContent=`Cambio modalità non riuscito: ${e.message}`;}
 finally{if(toggle)toggle.disabled=false;}
}
function fillSelect(select,items,value,labelFn){if(!select||document.activeElement===select)return;const local=select.value;const selected=dspFormDirty&&[...select.options].some(o=>o.value===local)?local:value;const signature=items.map(x=>`${x.id||x.name}\u001f${labelFn(x)}`).join('\u001e');if(select.dataset.optionsSignature!==signature){select.replaceChildren();for(const item of items){const opt=document.createElement('option');opt.value=item.id||item.name;opt.textContent=labelFn(item);select.appendChild(opt)}select.dataset.optionsSignature=signature;}if(selected&&[...select.options].some(o=>o.value===selected))select.value=selected}
function importedProfile(kind,id){return (cache.components?.imported?.[kind]||[]).find(x=>x.path===id||x.id===id)}
function profileEntry(kind,id){
 if(!id)return null;
 if(kind==='eq'&&id==='amir')id='q-acoustics-3020i-asr-amir';
 if(kind==='filter'){
   const filters=cache.profiles?.filters?.filters||{};
   return filters[id]||importedProfile('filters',id)||null;
 }
 if(kind==='eq'){
   const profiles=cache.profiles?.eq?.profiles||[];
   return profiles.find(x=>x.id===id)||importedProfile('eq',id)||null;
 }
 if(kind==='mod'){
   const profiles=cache.profiles?.modulators?.profiles||[];
   return profiles.find(x=>x.id===id)||importedProfile('modulators',id)||null;
 }
 return null;
}
function profileName(kind,id){
 if(id==='off')return 'Disattivata';
 if(!id)return 'N/D';
 const entry=profileEntry(kind,id);
 return entry?.display_name||entry?.label||entry?.name||String(id).split(/[\\/]/).pop();
}
function profileLabel(id){return profileName('mod',id)||'N/D'}
function filterLabel(name){return profileName('filter',name)||'N/D'}
function eqLabel(id){
 if(!id||id==='off')return 'Disattivata';
 const canonical=id==='amir'?'q-acoustics-3020i-asr-amir':id;
 return profileName('eq',canonical)||'N/D';
}
function renderProfileCategories(){
 const row=(title,detail,state='CONFIGURATO')=>itemRow(title,detail,state);
 const filters=cache.profiles?.filters?.filters||{};
 const filterRows=Object.entries(filters).map(([id,f])=>row(f.display_name||id,`${id} · ${f.oversampling??'N/D'}× · ${f.total_taps??'N/D'} tap · catalogo ${f.validation_state||'runtime catalog'}`,'CATALOGO'));
 for(const f of cache.components?.imported?.filters||[])filterRows.push(row(f.display_name||f.id,`${f.id} · ${f.validation||'importato'} · ${f.qualification_state||'qualifica non eseguita'} · ${f.runtime_eligible?'caricabile':'quarantena'}`,f.runtime_eligible?'RUNTIME':'QUARANTENA'));
 const eqRows=(cache.profiles?.eq?.profiles||[]).map(e=>row(e.display_name||e.label||e.id,`${e.id} · ${e.source||e.validation||'profilo riconosciuto dal motore'}`,e.validation||'RUNTIME'));
 for(const e of cache.components?.imported?.eq||[])eqRows.push(row(e.display_name||e.id,`${e.id} · CAEQ · ${e.validation||'importato'} · ${e.qualification_state||'qualifica non eseguita'} · ${e.runtime_eligible?'caricabile':'quarantena'}`,e.runtime_eligible?'RUNTIME':'QUARANTENA'));
 const mods=(cache.profiles?.modulators?.profiles||[]).map(p=>row(p.label,`${p.id} · ordine ${p.order??'N/D'} · ${p.description||''} · ${p.implementation||'N/D'}`,p.virtual_validation==='pass'?'SIM PASS':'CATALOGO'));
 for(const m of cache.components?.imported?.modulators||[])mods.push(row(m.display_name||m.id,`${m.id} · specifica di ricerca, non eseguibile nel runtime`,'SOLO RICERCA'));
 const other=[];for(const [kind,arr] of Object.entries(cache.components?.imported||{})){if(['filters','eq','modulators'].includes(kind))continue;for(const x of arr||[])other.push(row(x.display_name||x.id,`${x.id} · ${kind} · ${x.validation||'stato non disponibile'}`,'IMPORTATO'));}
 for(const [id,items] of [['profile-filters',filterRows],['profile-eq',eqRows],['profile-modulators',mods],['profile-other',other]]){const host=$(id);if(host)host.replaceChildren(...(items.length?items:[Object.assign(document.createElement('p'),{className:'mutedline',textContent:'Nessun profilo disponibile in questa categoria.'})]));}
}
function renderProfiles(data){const profiles=(data?.modulators?.profiles)||[];cache.profiles=data;
 renderProfileCategories();
 const serverCurrent=cache.config?.staged?.dsd_modulator||cache.config?.configured?.dsd_modulator?.value||'ca.ref.05';const current=dspFormDirty?$('mod-select')?.value||serverCurrent:serverCurrent;fillSelect($('mod-select'),profiles,current,p=>`${p.label} · ordine ${p.order} · ${p.virtual_validation==='pass'?'validato in sandbox':'stato da verificare'}`);
 const builtin=(data?.eq?.profiles||[]).filter(eq=>eq.runtime_eligible);
 const imported=cache.components?.imported?.eq||[];
 for(const eq of builtin){const value=eq.id,label=`${eq.display_name||eq.label||eq.id} · motore integrato`;
   addOption($('eq-select'),value,label);addOption($('direct-eq'),value,label);
 }
 for(const eq of imported){if(!eq.runtime_eligible&&!simulationInfo.enabled)continue;const value=eq.path,label=`${eq.display_name||eq.id} · CAEQ ${eq.runtime_eligible?'runtime qualificato':'Sandbox · quarantena'}`;
   addOption($('eq-select'),value,label);addOption($('direct-eq'),value,label);
 }
 renderOverview();
}
function renderFilters(data){const filters=data?.filters||{};const entries=Object.entries(filters).map(([name,m])=>({id:name,...m}));
 const imported=cache.components?.imported?.filters||[];for(const f of imported){if(f.runtime_eligible)entries.push({id:f.path,display_name:f.display_name||f.id,custom:true,oversampling:f.oversampling,taps_per_phase:f.taps_per_phase,total_taps:f.total_taps,phase:f.phase});}
 const serverCurrent=cache.config?.staged?.filter||cache.config?.configured?.filter?.value||'x8_lin_1024.caf';const current=dspFormDirty?$('filter-select')?.value||serverCurrent:serverCurrent;fillSelect($('filter-select'),entries,current,f=>`${f.display_name||f.id}${f.custom?' · importato · runtime qualificato':` · ${f.oversampling}× ${f.phase==='minima'||f.phase==='minimum'?'minima':'lineare'} · catalogo`}`);
 const runtimeEntries=entries.filter(f=>!f.custom);fillSelect($('live-filter'),runtimeEntries,current,f=>`${f.display_name||f.id} · ${f.oversampling}×`);
 updateFilterDetails($('filter-select').value,filters,entries);
 $('filter-select').onchange=()=>updateFilterDetails($('filter-select').value,filters,entries);
}
function updateFilterDetails(name,filters,entries=[]){const f=filters[name]||entries.find(x=>x.id===name);if(!f)return;const label=f.display_name||name;set('dsp-filter-config',label);set('dsp-filter-size',f.total_taps?`${f.oversampling} × ${f.taps_per_phase} (${f.total_taps} tap)`:'N/D · filtro importato');set('dsp-filter-delay',f.delay_ms!==undefined?`${f.delay_ms} ms`:'N/D');set('dsp-filter-stop',f.design?.stopband_peak_db!==undefined?`${f.design.stopband_peak_db} dB da ${Math.round(f.design.stopband_from_hz/100)/10} kHz`:'verifica offline');set('metric-filter',label);set('metric-filter-foot',f.custom?'Componente CAf importato':`${f.oversampling}× · ${f.phase||'N/D'} · ${f.delay_ms??'N/D'} ms`);}
function setPathMode(mode,remember=true){
 const direct=mode==='direct';
 const directDsd=mode==='direct_dsd';
 const pcmDirect=mode==='pcm_direct';
 const dsd=mode==='dsd';
 if(remember&&previousPathMode!=='direct'&&previousPathMode!=='direct_dsd')lastFirOutputMode=$('output-mode').value||lastFirOutputMode;
 previousPathMode=direct?'direct':directDsd?'direct_dsd':pcmDirect?'pcm_direct':dsd?'dsd':'fir';
 document.body.classList.toggle('direct-mode',direct);
 document.body.classList.toggle('direct-dsd-mode',directDsd);
 document.body.classList.toggle('pcm-direct-mode',pcmDirect);
 document.body.classList.toggle('path-output-choice',!direct&&!directDsd&&!pcmDirect&&!dsd);
 document.body.classList.toggle('path-pcm-quantizer',!direct&&!directDsd&&!pcmDirect&&!dsd&&$('output-mode').value!=='dsd256');
 document.body.classList.toggle('path-dsd-out',dsd||directDsd);
 $('path-mode').value=previousPathMode;
 if(direct||pcmDirect)$('output-mode').value='pcm';else if(dsd||directDsd)$('output-mode').value='dsd256';else $('output-mode').value='pcm';
 $('output-mode').disabled=direct||directDsd||pcmDirect;
 $('direct-eq').disabled=direct||directDsd;
 $('direct-asrc').disabled=direct||directDsd;
 $('filter-select').required=!direct&&!directDsd&&!pcmDirect;
 $('mod-select').required=dsd||directDsd;
 $('mod-select').disabled=!dsd&&!directDsd;
 $('path-note').textContent=direct?'Direct Bypass è sample-preserving: EQ, FIR, ASRC, gain, dither e quantizzazione DSP sono esclusi.':directDsd?'Direct 1:1 → DSD256: PCM nativo (44100/88200/176400 Hz) alimenta direttamente cascata half-band e modulatore; EQ, FIR, ASRC, gain e dither sono esclusi.':pcmDirect?'PCM Direct Auto: simulazione del match; nessun audio o clock compensation runtime viene eseguito.':dsd?'PCM → DSD: EQ, FIR/CAF, ASRC e gain alimentano half-band e modulatore; dither/quantizzatore PCM sono esclusi.':'PCM DSP: EQ → FIR/CAF → ASRC opzionale → gain/headroom → dither opzionale → quantizzatore PCM finale.';
 set('mod-base-state',direct||pcmDirect?'Non utilizzato':(dsd||directDsd)?'Configurato per DSD256 via DoP':'Non utilizzato · uscita PCM');
 set('dither-base-state',direct||directDsd||pcmDirect?'Dither PCM escluso dal percorso Direct.':dsd?'Dither PCM escluso: la codifica DSD non usa il quantizzatore PCM.':'Dither applicato una sola volta al quantizzatore PCM finale; non riduce il rumore ambientale.');
 updateDitherAvailability();
 globalThis.ChronauraPlayerHome?.syncPreset?.();
}
function updateDitherAvailability(){const direct=['direct','direct_dsd','pcm_direct'].includes($('path-mode').value),dsd=$('output-mode').value==='dsd256',applicable=!direct&&!dsd;document.body.classList.toggle('path-pcm-quantizer',applicable);document.body.classList.toggle('path-dsd-out',dsd);$('dither-select').disabled=!applicable;$('apply-live-dither').disabled=!applicable||simulationInfo.enabled;$('dither-select').title=applicable?'Dither del quantizzatore PCM finale; NS2 è sperimentale e non è NR':'Non applicabile in Direct o PCM→DSD';}
function renderConfig(c){
 cache.config=c;
 const q=c.configured||{},st=c.staged||{};
 const chosen=k=>st[k]!==undefined?st[k]:val(q[k]);
 const mode=chosen('path_mode')||'fir';
 const dspForm=$('dsp-form');
 const formHasFocus=!!(dspForm&&dspForm.contains(document.activeElement));
 if(!dspFormDirty&&!formHasFocus){
   const out=chosen('output_mode')||'pcm';
   if(mode!=='direct')lastFirOutputMode=out;
   previousPathMode=mode==='direct'?(out==='dsd256'?'direct_dsd':'direct'):mode==='pcm_direct'?'pcm_direct':out==='dsd256'?'dsd':'fir';
   $('path-mode').value=previousPathMode;
   $('output-mode').value=out;
   $('eq-select').value=chosen('eq')||'off';
   $('gain-input').value=chosen('gain_db')??-6;
   $('drift-select').value=String(chosen('drift')==='on'||chosen('drift')===true);
   $('direct-eq').value=chosen('direct_eq')||'off';
   $('direct-asrc').value=String(chosen('direct_asrc')==='on'||chosen('direct_asrc')===true);
   $('direct-clock-monitor').value=String(chosen('direct_clock_monitor')===undefined?true:chosen('direct_clock_monitor')===true||chosen('direct_clock_monitor')==='true'||chosen('direct_clock_monitor')==='on');
   $('capture-rate').value=String(chosen('capture_rate')||44100);
   $('pcm-direct-rate').value=String(chosen('capture_rate')||44100);
   $('pcm-direct-bits').value=String(chosen('pcm_direct_bits')||24);
   const validBits=Number(chosen('bits')||24),containerBits=Number(chosen('pcm_container_bits')||32);
   const pcmFormat=`${validBits}:${containerBits}`;
   $('pcm-format').value=[...$('pcm-format').options].some(o=>o.value===pcmFormat)?pcmFormat:'24:32';
   const configuredDither=chosen('dither_mode')??(chosen('dither')===false||chosen('dither')==='off'?'off':'tpdf');
   $('dither-select').value=['off','tpdf','tpdf_ns1','tpdf_ns2','hp_tpdf','hp_tpdf_ns1','hp_tpdf_ns2'].includes(configuredDither)?configuredDither:'tpdf';
   $('live-dither').value=cache.status?.engine?.dsp?.dither_mode||((cache.status?.engine?.dsp?.dither_enabled===false)?'off':'tpdf');
   $('eq-auto-select').value=String(chosen('eq_auto_headroom')===undefined?true:(chosen('eq_auto_headroom')===true||chosen('eq_auto_headroom')==='on'));
   $('live-eq-auto').value=cache.status?.engine?.dsp?.eq?.auto_headroom===false?'off':'on';
   $('live-eq').value=(cache.status?.engine?.dsp?.eq?.active?'on':'off');
   $('live-gain').value=chosen('gain_db')??-6;
   setPathMode(previousPathMode,false);
   $('output-mode').disabled=previousPathMode==='direct'||previousPathMode==='direct_dsd'||mode==='pcm_direct';
   const selectedProfile=chosen('dsd_modulator')||'ca.ref.05';
   if($('mod-select')&&[...$('mod-select').options].some(o=>o.value===selectedProfile))$('mod-select').value=selectedProfile;
   const selectedFilter=chosen('filter')||'x8_lin_1024.caf';
   if($('filter-select')&&[...$('filter-select').options].some(o=>o.value===selectedFilter))$('filter-select').value=selectedFilter;
   set('mod-base-state',['direct','pcm_direct'].includes(previousPathMode)?'Bypassato':['dsd','direct_dsd'].includes(previousPathMode)?`${profileLabel(selectedProfile)} · configurato · DSD256 via DoP`:'Bypassato · PCM DSP');
   updateDitherAvailability();
 }
 set('input-device',chosen('capture_match'));
 set('input-dev',chosen('capture_dev'));
 set('input-backend',fmt(q.audio_backend)||'ALSA');
 set('input-lock','N/D · lock S/PDIF non esposto dal backend');
 set('output-device',chosen('playback_match'));
 set('output-dev',chosen('playback_dev'));
 set('output-mode-config',chosen('output_mode'));
 set('dsp-output-mode',chosen('output_mode')||'N/D');
 set('dsp-profile',profileLabel(chosen('dsd_modulator')));
 set('metric-filter',filterLabel(chosen('filter')));
 const configuredEq=mode==='direct'?chosen('direct_eq'):mode==='pcm_direct'?'off':chosen('eq');set('dsp-eq-config',eqLabel(configuredEq));set('dsp-eq-state',configuredEq&&configuredEq!=='off'?'Configurata · non implica caricamento runtime':'Disattivata');
 set('eq-base-state',configuredEq&&configuredEq!=='off'?`${eqLabel(configuredEq)} · configurata`: 'Bypassata · nessun profilo EQ selezionato');
 set('fir-base-state',['direct','pcm_direct'].includes(mode)?'Bypassato':`${filterLabel(chosen('filter'))} · configurato`);
 if(Object.keys(st).length&&st.state!=='applied'){$('staged-msg').textContent='Modifiche staged presenti; non ancora applicate al motore.';}
 else if(st.state==='applied'){$('staged-msg').textContent='Ultima configurazione staged applicata al file Engine. Il runtime cambia al successivo avvio.';}
 if(dspFormDirty||formHasFocus){$('staged-msg').textContent='Modifiche locali in corso. Il refresh automatico non le sovrascriverà.';}renderOverview();
}
function endpointOptions(direction){
 const model=globalThis.ChronauraEndpoints;
 if(model){model.setConfigured(direction,findConfiguredEndpoint(direction));return model.normalize(direction,{includeSimulated:true}).map(x=>({id:x.id,label:x.label}));}
 const result=[];
 for(const card of (cache.devices?.cards||[])) for(const ep of (card.endpoints||[])){
   if(card.selectable===false||ep.selectable===false)continue;
   if(!(ep.directions||[]).includes(direction))continue;
   const usb=card.usb?` · USB ${card.vid||''}:${card.pid||''}`:'';
   result.push({id:ep.id,label:`${card.name||card.id} · ${ep.description} · ${ep.id}${usb}${card.simulated||ep.simulated?' · VIRTUALE':''}`});
 }
 return result;
}
function findConfiguredEndpoint(direction){
 const c=cache.config||{},q=c.configured||{},st=c.staged||{};
 const match=String(st[direction==='capture'?'capture_match':'playback_match']??val(q[direction==='capture'?'capture_match':'playback_match'])??'').toLowerCase();
 const dev=Number(st[direction==='capture'?'capture_dev':'playback_dev']??val(q[direction==='capture'?'capture_dev':'playback_dev']));
 for(const card of (cache.devices?.cards||[])){
   const matches=match&&[card.id,card.driver,card.name].some(x=>String(x||'').toLowerCase()===match);
   if(!matches)continue;
   for(const ep of (card.endpoints||[]))if(ep.device_index===dev&&(ep.directions||[]).includes(direction))return ep.id;
 }
 return '';
}
function overviewSelection(key,chosen){
 if(!dspFormDirty){
  // TST-102: canonicalize raw UI values (direct_dsd/dsd) also for saved
  // staged/configured selections, mirroring the dirty branch below.
  const raw=chosen(key);
  if(key==='path_mode')return raw==='direct_dsd'?'direct':raw==='dsd'?'fir':raw;
  if(key==='output_mode')return chosen('path_mode')==='direct_dsd'||chosen('path_mode')==='dsd'?'dsd256':raw;
  return raw;
 }
 const mode=$('path-mode').value;
 if(key==='path_mode')return mode==='dsd'?'fir':mode==='direct_dsd'?'direct':mode;
 if(key==='output_mode')return mode==='dsd'||mode==='direct_dsd'?'dsd256':$('output-mode').value;
 if(key==='filter')return $('filter-select').value||chosen(key);
 if(key==='dsd_modulator')return $('mod-select').value||chosen(key);
 if(key==='eq')return mode==='direct'||mode==='direct_dsd'?$('direct-eq').value:$('eq-select').value;
 if(key==='direct_eq')return $('direct-eq').value;
 return chosen(key);
}
function profileState(kind,id,{bypassed=false,active=false,loaded=false}={}){
 const name=profileName(kind,id);
 if(bypassed)return `Bypassato — non attivo${id&&id!=='off'?` · ${name} conservato`:''}`;
 if(!id||id==='off')return kind==='eq'?'Disattivata':'Non configurato';
 const entry=profileEntry(kind,id);
 if(!entry)return 'Profilo non riconosciuto · non validato';
 if(entry.runtime_eligible===false)return 'Non idoneo al runtime · quarantena';
 if(simulationInfo.enabled)return 'Simulato · nessun runtime';
 if(active)return 'Attivo · runtime';
 if(loaded)return 'Caricato · non attivo';
 if(kind==='eq'&&entry.validation==='provenance-needs-verification')return 'Configurato · provenienza non verificata';
 if(entry.runtime_eligible===true)return 'Validato dal Component Manager · non caricato';
 return 'Catalogato · non caricato';
}
let _lastPipelineArgs=null;
function renderPipeline(args){
  _lastPipelineArgs=args;
  const {path,output,eq,filter,mod,endpointName,configuredOnly,runtimeDsp,runtimeEngine}=args;
 const pipeline=cache.profiles?.pipeline;
 // TST-102: canonical path/output (direct_dsd -> direct+dsd256, dsd -> fir+dsd256)
 // defending renderers against raw UI values from staged/configured.
 if(path==='direct_dsd'){path='direct';output='dsd256';}
 else if(path==='dsd'){path='fir';output='dsd256';}
 const orderKey=path==='direct'?(output==='dsd256'?'direct_to_dsd':'direct_bypass'):path==='pcm_direct'?'pcm_direct':output==='dsd256'?'pcm_to_dsd':'pcm_dsp';
 // TST-102: bundled fallback mirroring pipeline_overview.py, used ONLY when the
 // served catalog lacks the key (e.g. older VM42 catalog without direct_to_dsd).
 const FALLBACK_ORDERS={pcm_dsp:['input','ring_buffer','eq','fir','asrc','gain','dither','quantizer','output'],pcm_to_dsd:['input','ring_buffer','eq','fir','asrc','gain','halfband','mod','dop','output'],direct_bypass:['input','ring_buffer','direct','output'],direct_to_dsd:['input','ring_buffer','direct','halfband','mod','dop','output'],pcm_direct:['input','pcm_direct','output']};
 const FALLBACK_BYPASSED={pcm_dsp:['halfband','mod','dop'],pcm_to_dsd:['dither','quantizer'],direct_bypass:['eq','fir','asrc','gain','dither','quantizer','halfband','mod','dop'],direct_to_dsd:['eq','fir','asrc','gain','dither','quantizer'],pcm_direct:['ring_buffer','eq','fir','asrc','gain','dither','quantizer','halfband','mod','dop']};
 let order=pipeline?.orders?.[orderKey]||FALLBACK_ORDERS[orderKey]||[];
 let bypassed=pipeline?.bypassed?.[orderKey]||FALLBACK_BYPASSED[orderKey]||[];
 // Rack multichannel: the signal-path card must show the MC chain, not the
 // stereo FIR/EQ/DSD pipeline. Stage ids mc_* are rendered by stageInfo below;
 // stereo-only stages are bypassed (light-MC policy: no per-channel long FIR,
 // no DSD/DoP modulation). Mode: body dataset (ChronauraPlayerHome), else the
 // Channel Mapper model format.
 const mcMode=document.body?.dataset?.processingMode==='multichannel'
   ||(()=>{try{const f=window.ChronauraChannelMapper?.state?.().format;return !!f&&f!=='stereo';}catch{return false;}})();
 let mcCfg=null,mcDevices=[];
 if(mcMode){
   mcCfg=cache.config?.staged?.mc??cache.config?.configured?.mc?.value??cache.config?.configured?.mc??null;
   mcDevices=Array.isArray(mcCfg?.playback_devices)&&mcCfg.playback_devices.length?mcCfg.playback_devices:[];
   const mcOutputIds=mcDevices.length?mcDevices.map((_,i)=>`mc_output_${i}`):(mcCfg?.playback_endpoint?['mc_output_0']:['mc_outputs_unassigned']);
   order=['input','mc_decode','mc_matrix','mc_dsp','mc_patchbay',...mcOutputIds];
   bypassed=['eq','fir','asrc','dither','quantizer','halfband','mod','dop'];
 }
 const direct=path==='direct',pcmDirect=path==='pcm_direct',dsd=output==='dsd256';
 const eqName=eqLabel(eq),filterName=filterLabel(filter),modName=profileLabel(mod);
 const runtimeFilter=runtimeDsp.filter||{};
 const runtimeFilterPath=String(runtimeFilter.path||'').split(/[\\/]/).pop();
 const filterLoaded=!!cache.status?.connected&&(runtimeFilter.name===filterName||runtimeFilterPath===filter);
 const filterState=profileState('filter',filter,{active:filterLoaded&&!['direct','pcm_direct'].includes(runtimeDsp.path_mode),loaded:filterLoaded});
 const runtimeEq=runtimeDsp.eq||{};
 const eqMatches=(runtimeEq.profile==='amir'&&eq==='q-acoustics-3020i-asr-amir')||runtimeEq.profile===eq;
 const eqLoaded=!!cache.status?.connected&&eqMatches&&runtimeEq.loaded===true;
 const eqState=profileState('eq',eq,{active:eqLoaded&&runtimeEq.active===true,loaded:eqLoaded});
 const runtimeMod=runtimeEngine.dsd_modulator;
 const modLoaded=!!cache.status?.connected&&runtimeEngine.output_mode==='dsd256'&&runtimeMod===mod;
 const modState=profileState('mod',mod,{active:modLoaded,loaded:modLoaded});
 const config=cache.config||{},configured=config.configured||{},staged=config.staged||{};
 const chosenConfig=key=>staged[key]!==undefined?staged[key]:val(configured[key]);
 const validBits=Number(chosenConfig('bits')||24),containerBits=Number(chosenConfig('pcm_container_bits')||32);
 const containerName={16:'S16_LE',24:'S24_3LE',32:'S32_LE'}[containerBits]||'formato non valido';
 const ditherMode=chosenConfig('dither_mode')||(chosenConfig('dither')===false||chosenConfig('dither')==='off'?'off':'tpdf');
 const ditherLabel={off:'OFF',tpdf:'TPDF',tpdf_ns1:'TPDF + NS1 sperimentale',tpdf_ns2:'TPDF + NS2 sperimentale',hp_tpdf:'HP-TPDF sperimentale',hp_tpdf_ns1:'HP-TPDF + NS1 sperimentale',hp_tpdf_ns2:'HP-TPDF + NS2 sperimentale'}[ditherMode]||'TPDF';
 const ditherState=direct||pcmDirect?'Escluso · Direct sample-preserving':
  dsd?'Escluso · percorso PCM→DSD':
  simulationInfo.enabled?'Configurato nel Sandbox · nessun audio elaborato':
  cache.status?.connected&&runtimeEngine.output_mode==='pcm'&&runtimeDsp.path_mode!=='direct'
   ?`Runtime ${runtimeDsp.dither_mode|| (runtimeDsp.dither_enabled===false?'OFF':'TPDF')} · ${runtimeDsp.bits||validBits} bit validi`
   :`Staged/configurato ${ditherLabel} · ${validBits} bit validi in ${containerName}`;
 const stageInfo=id=>{
   if(id==='input')return {title:'Ingresso audio',glyph:'⇥',detail:`${endpointName('capture')} · ${configuredOnly?'configurato':'runtime'}`};
   if(id==='eq')return {title:'EQ',glyph:'≋',detail:`${eqName} · ${profileState('eq',eq,{bypassed:direct||pcmDirect,active:eqLoaded&&runtimeEq.active===true,loaded:eqLoaded})}`};
   if(id==='fir')return {title:'FIR / CAF',glyph:'⌁',detail:`${filterName} · ${profileState('filter',filter,{bypassed:direct||pcmDirect,active:filterLoaded&&!['direct','pcm_direct'].includes(runtimeDsp.path_mode),loaded:filterLoaded})}`};
   if(id==='asrc')return {title:'ASRC',glyph:'↝',detail:`${chosenConfig('drift')===false||chosenConfig('drift')==='off'?'Bypass configurato':'Correzione deriva opzionale'}${direct||pcmDirect?' · escluso':''}`};
   if(id==='gain')return {title:'Gain',glyph:'↘',detail:`${chosenConfig('gain_db')??-6} dB configurati${direct||pcmDirect?' · escluso':''}`};
   if(id==='dither')return {title:'Dither PCM',glyph:'∿',detail:`${ditherState} · quantizzazione PCM finale, non denoiser`};
   if(id==='quantizer')return {title:'Quantizzatore PCM',glyph:'▦',detail:'Riduzione alla profondità PCM configurata; il dither precede questo stadio'};
   if(id==='ring_buffer')return {title:'Ring Buffer SPSC',glyph:'⇄',detail:'Buffer stereo preallocato tra Capture e DSP'};
   if(id==='halfband')return {title:'Interpolazione half-band',glyph:'↗',detail:'Stadi di interpolazione del percorso PCM→DSD256'};
   if(id==='dop')return {title:'DoP packing',glyph:'▥',detail:'Confezionamento DoP stereo S32_LE con marker alternati'};
   if(id==='mod')return {title:'PCM → DSD',glyph:'◉',detail:`${modName} · ${pcmDirect||!dsd?'Non utilizzato':modState}${direct&&dsd?' · 1:1 senza FIR/EQ/ASRC':''}`};
   if(id==='direct')return {title:'Direct Bypass',glyph:'⇢',detail:dsd?'1:1 sample-preserving verso half-band + modulatore DSD · nessun FIR/EQ/ASRC':'Percorso strict sample-preserving · nessun DSP/ASRC · clock non qualificato'};
   if(id==='pcm_direct')return {title:'PCM Direct',glyph:'⇢',detail:simulationInfo.enabled?'Simulato · nessun PCM aperto':'Non implementato nel runtime nativo'};
   if(id==='mc_decode')return {title:'Decode / Feeder',glyph:'▣',detail:'IEC 60958/61937 → decode PCM multicanale → feeder/ASRC · predisposizione, backend non qualificato su VM42'};
   if(id==='mc_matrix'){ const mcS=(mcCfg?.topology==='matrix'&&mcCfg?.layout==='2.0')?' - destinazione forzata 2.0: downmix Lo/Ro esplicito (topology=matrix, output_channels=2, norma 0.55 dichiarata)':' - dal Channel Mapper (nessun coefficiente inventato)'; return {title:'Matrice / Router',glyph:'⊞',detail:'Downmix/upmix e bass management per nomi canale'+mcS}; }
   if(id==='mc_dsp')return {title:'DSP zone MC',glyph:'≋',detail:'Trim/delay per zona, crossover LR4 opzionale · leggero: niente FIR lunghi per-canale, niente DSD/DoP'};
   if(id==='mc_patchbay')return {title:'Patchbay MC',glyph:'⇪',detail:'Canali logici → slot HW (singolo/multi-device, master + follower ASRC) · runtime non ancora applicato'};
   if(id.startsWith('mc_output_')){
    const idx=Number(id.slice('mc_output_'.length)),ep=mcDevices[idx]||mcCfg?.playback_endpoint||'endpoint non dichiarato';
    const assign=mcCfg?.output_assignment||{};
    const slots=Object.entries(assign).filter(([,a])=>mcDevices.length?(a&&typeof a==='object'?a.endpoint===ep:false):true).map(([logical,a])=>`ch ${logical} → HW slot ${a&&typeof a==='object'?a.slot:a}`).sort();
    const role=mcDevices.length?(idx===0?'master clock':'follower ASRC'):'singolo device';
    return {title:`Uscita ${idx+1} · ${role}`,glyph:'⇤',detail:`${ep} · ${slots.length?slots.join(' · '):'nessuno slot assegnato'} · ${configuredOnly?'configurato':'runtime'}`};
   }
   if(id==='mc_outputs_unassigned')return {title:'Uscite non assegnate',glyph:'⇤',detail:'Nessun binding nel Patchbay MC (playback_devices/playback_endpoint assenti): assegnare device e slot HW prima dell’avvio; nessuna uscita stereo dedotta'};
   if(id==='output')return {title:'Uscita audio',glyph:'⇤',detail:`${endpointName('playback')} · ${configuredOnly?'configurato':'runtime'}`};
   return {title:id,glyph:'·',detail:'Stadio non riconosciuto'};
 };
 const chain=$('chain'),bypassHost=$('chain-bypassed');
 const createNode=(id,bypass=false)=>{
   const info=stageInfo(id),button=document.createElement('button');
   button.type='button';button.className=`node${bypass?' bypassed':''}${simulationInfo.enabled?' simulated':''}${id==='direct'||id==='pcm_direct'?' direct':''}${selectedPipelineNode===id?' selected':''}`;
   button.dataset.node=id;button.dataset.info=info.detail;
   if(id.startsWith('mc_output_'))button.dataset.mcOutput=String(Number(id.slice('mc_output_'.length)));
   const glyph=document.createElement('div');glyph.className='glyph';glyph.textContent=info.glyph;
   const title=document.createElement('b');title.textContent=info.title;
   const detail=document.createElement('small');detail.textContent=info.detail;
   button.append(glyph,title,detail);return button;
 };
 chain.replaceChildren();
 order.forEach((id,index)=>{if(index) {const arrow=document.createElement('span');arrow.className='arrow';arrow.textContent='→';chain.append(arrow);}chain.append(createNode(id,false));});
 bypassHost.replaceChildren();
 if(bypassed.length){
   bypassHost.hidden=false;
   const title=document.createElement('div');title.className='chain-bypassed-title';title.textContent='Non attivi nel percorso';
   const list=document.createElement('div');list.className='chain-bypassed-items';
   for(const id of bypassed)list.append(createNode(id,true));
   bypassHost.append(title,list);
 }else bypassHost.hidden=true;
 if(!order.length){$('nodeinfo').textContent='Catalogo pipeline non disponibile.';}
 else if(simulationInfo.enabled){$('nodeinfo').textContent='Sandbox · profili e formati simulati, nessun audio o clock reale.';}
 else if(dspFormDirty){$('nodeinfo').textContent='Anteprima locale non salvata; il runtime resta invariato.';}
 else if(cache.status?.connected){$('nodeinfo').textContent='Stato runtime separato dalla configurazione staged.';}
 else $('nodeinfo').textContent='Configurazione staged; nessun flusso runtime aperto.';
}
function renderClockOverview(path){
 const status=cache.status?.engine||{},dsp=status.dsp||{},capture=status.capture||{},playback=status.playback||{};
 const cap=capture.negotiated||{},play=playback.negotiated||{},drift=dsp.drift||{};
 if(simulationInfo.enabled){
   set('clock-source','Simulato · non misurato');set('clock-destination','Simulato · non misurato');
   set('fifo-fill','Simulato · nessun flusso');set('clock-drift','Simulato · non misurato');
   set('asrc-ratio','Non applicabile · nessun audio');set('clock-errors','Simulato · nessun flusso');
   set('clock-sync-mode','Sandbox · telemetria non misurata');return;
 }
 if(path==='pcm_direct'){
   set('clock-source','Non implementato · nessuna cattura nativa');set('clock-destination','Non implementato · nessuna uscita nativa');
   set('fifo-fill','Non implementato');set('clock-drift','Non implementato');
   set('asrc-ratio','Non implementato');set('clock-errors','Non implementato');
   set('clock-sync-mode','Non implementato · PCM Direct rifiutato dal motore nativo');return;
 }
 if(!cache.status?.connected){
   set('clock-source','N/D · Engine non collegato');set('clock-destination','N/D · Engine non collegato');
   set('fifo-fill','N/D');set('clock-drift','N/D');set('asrc-ratio','N/D');set('clock-errors','N/D');set('clock-sync-mode','N/D');return;
 }
 const clockLabel=value=>value?String(value).replace('alsa-endpoint-clock-not-physically-qualified','ALSA endpoint · dominio fisico non qualificato'):'Non esposto dal backend';
 set('clock-source',clockLabel(cap.clock_domain));set('clock-destination',clockLabel(play.clock_domain));
 set('fifo-fill',typeof drift.fill_ms==='number'?`${drift.fill_ms.toFixed(1)} ms`:'N/D');
 set('clock-drift',typeof drift.estimated_ppm==='number'?`${drift.estimated_ppm.toFixed(1)} ppm`:'N/D · stima non pronta');
 set('asrc-ratio',path==='direct'?'Nessuno · Direct Bypass strict':drift.enabled===true&&typeof drift.ratio_ppm==='number'?(1+drift.ratio_ppm/1e6).toFixed(9):'Disattivato');
 const ce=capture.errors||{},pe=playback.errors||{};
 set('clock-errors',`${ce.xruns??'N/D'} XRUN · ${pe.input_underruns??'N/D'} underrun · ${ce.overflows??'N/D'} overflow`);
 set('clock-sync-mode',path==='direct'?'Direct Bypass Strict · nessun ASRC; sincronismo non certificato':`${dsp.clock_integrity||'N/D'} · feedback USB fisico non verificato`);
}
function renderRackGuide(){
 const api=$('rack-guide-api'),output=$('rack-guide-output'),config=$('rack-guide-config');
 if(!api||!output||!config)return;
 const connected=apiReachable===true;
 const safety=cache.safety||{};
 const outputId=findConfiguredEndpoint('playback');
 const outputName=(()=>{for(const card of cache.devices?.cards||[])for(const ep of card.endpoints||[])if(ep.id===outputId)return `${card.name||card.id} · ${ep.description||ep.id}${card.simulated||ep.simulated?' · virtuale':''}`;return outputId?'Endpoint configurato · non presente nell’inventario':'Nessuna uscita configurata';})();
 const configured=!!cache.config?.configured;
 const staged=!!cache.config?.staged;
 const dirty=!!dspFormDirty;
 const runtime=!!cache.status?.connected;
 const simulation=simulationInfo.enabled===true;
 const setStep=(node,kind,note)=>{node.dataset.state=kind;const text=node.querySelector('small');if(text)text.textContent=note;};
 setStep(api,connected?(safety.can_start===false?'warning':'ready'):'pending',!connected?'Studio non raggiungibile · controlla il collegamento.':safety.can_start===false?'Studio online · Safety blocca l’avvio: apri System per i dettagli.':'Studio online · preflight Safety disponibile.');
 setStep(output,outputId?'ready':'warning',outputName);
 setStep(config,dirty?'warning':configured||staged?'ready':'pending',dirty?'Hai modifiche locali non salvate · apri Config per salvarle.':configured||staged?'Configurazione presente · '+(runtime?'Engine collegato':simulation?'Sandbox virtuale':'Engine fermo'):'Nessuna configurazione caricata.');
 const ready=connected&&!!outputId&&(configured||staged)&&safety.can_start===true&&!simulation;
 const state=$('rack-guide-state');
 if(state)state.textContent=ready?'PRONTO PER AVVIO':simulation?'SANDBOX':connected?'CONFIGURAZIONE INCOMPLETA':'OFFLINE';
 const foot=$('rack-guide-foot');
 if(foot)foot.textContent=simulation?'Sandbox attivo: le azioni restano virtuali e non aprono dispositivi audio.':runtime?'Engine connesso: evita modifiche live non necessarie.':safety.can_start===false?'L’avvio è impedito dal Safety Interlock. Correggi i blocchi prima di procedere.':'Quando i passaggi sono pronti, usa Start Engine. L’avvio resta subordinato al Safety Interlock.';
}
function renderOverview(){
 const c=cache.config||{},q=c.configured||{},st=c.staged||{},chosen=k=>st[k]!==undefined?st[k]:val(q[k]);
 const endpointName=direction=>{const id=findConfiguredEndpoint(direction);for(const card of cache.devices?.cards||[])for(const ep of card.endpoints||[])if(ep.id===id)return `${card.name||card.id} · ${ep.description}${card.simulated||ep.simulated?' · simulato':''}`;const match=chosen(direction==='capture'?'capture_match':'playback_match');return match?`${match} · endpoint non presente nell’inventario`:'Non configurato';};
 const path=overviewSelection('path_mode',chosen)||'fir',output=overviewSelection('output_mode',chosen)||'pcm';
 const direct=path==='direct',pcmDirect=path==='pcm_direct';
 const filter=overviewSelection('filter',chosen),mod=overviewSelection('dsd_modulator',chosen);
 const eq=direct?overviewSelection('direct_eq',chosen):overviewSelection('eq',chosen);
 const eqName=eqLabel(eq),filterName=filterLabel(filter),modName=profileLabel(mod);
 const configuredOnly=simulationInfo.enabled||!cache.status?.connected;
 const engine=cache.status?.engine||{},runtimeDsp=engine.dsp||{},runtimeEngine=engine.engine||{};
 set('overview-input',endpointName('capture'));set('overview-output',endpointName('playback'));
 const modeName=(p,o)=>p==='direct'?(o==='dsd256'?'Unprocessed → DSD256 (1:1)':'Unprocessed'):p==='pcm_direct'?'PCM Direct · Auto format matching':o==='dsd256'?'PCM → DSD256':'PCM DSP';
 set('overview-mode',`${dspFormDirty?'Anteprima non salvata: ':''}${modeName(path,output)}${cache.status?.connected?` · runtime: ${modeName(runtimeDsp.path_mode,runtimeEngine.output_mode)}`:''}`);
 const runtimeFilter=runtimeDsp.filter||{},runtimeFilterPath=String(runtimeFilter.path||'').split(/[\\/]/).pop();
 const filterLoaded=!!cache.status?.connected&&(runtimeFilter.name===filterName||runtimeFilterPath===filter);
 const filterActive=filterLoaded&&!['direct','pcm_direct'].includes(runtimeDsp.path_mode);
 const runtimeEq=runtimeDsp.eq||{},eqMatches=runtimeEq.profile===eq||(runtimeEq.profile==='amir'&&eq==='q-acoustics-3020i-asr-amir');
 const eqLoaded=!!cache.status?.connected&&eqMatches&&runtimeEq.loaded===true;
 const modLoaded=!!cache.status?.connected&&runtimeEngine.output_mode==='dsd256'&&runtimeEngine.dsd_modulator===mod;
 set('overview-filter',`${filterName} · ${profileState('filter',filter,{bypassed:direct||pcmDirect,active:filterActive,loaded:filterLoaded})}`);
 set('overview-eq',`${eqName} · ${profileState('eq',eq,{bypassed:direct||pcmDirect,active:eqLoaded&&runtimeEq.active===true,loaded:eqLoaded})}`);
 const ditherBits=Number(chosen('bits')||24),ditherContainer=Number(chosen('pcm_container_bits')||32);
 const ditherFormat={16:'S16_LE',24:'S24_3LE',32:'S32_LE'}[ditherContainer]||'contenitore non valido';
 const selectedDither=chosen('dither_mode')??(chosen('dither')===false||chosen('dither')==='off'?'off':'tpdf');
 const ditherStatus=direct?'Escluso · Direct sample-preserving':
  pcmDirect?'Simulato · nessun audio elaborato':
  output==='dsd256'?'Escluso · quantizzazione nel modulatore DSD':
  simulationInfo.enabled?`Sandbox · ${selectedDither.toUpperCase()} configurato; nessun audio elaborato`:
  dspFormDirty?`Anteprima non salvata · ${selectedDither.toUpperCase()}`:
  cache.status?.connected&&runtimeEngine.output_mode==='pcm'?`Runtime ${runtimeDsp.dither_mode|| (runtimeDsp.dither_enabled===false?'OFF':'TPDF')}`:
  `Configurato/staged · ${selectedDither.toUpperCase()}`;
 const ditherSummary=output==='dsd256'||direct||pcmDirect?ditherStatus:`${ditherStatus} · ${ditherBits} bit validi in ${ditherFormat}`;
 set('overview-dither',ditherSummary);
 set('overview-modulator',pcmDirect||output!=='dsd256'?'Non utilizzato':`${modName} · ${profileState('mod',mod,{active:modLoaded,loaded:modLoaded})}${direct?' · 1:1 senza FIR/EQ/ASRC':''}`);
 const cap=engine.capture?.negotiated||{},play=engine.playback?.negotiated||{};
 set('overview-rates',cap.rate||play.rate?`${cap.rate||'N/D'} → ${play.rate||'N/D'} Hz · runtime`: `N/D · ${simulationInfo.enabled?'simulazione, nessun flusso':'non negoziate'}`);
 const report=simulationInfo.enabled&&pcmDirect?cache.config?.pcm_direct:(cache.status?.connected&&pcmDirect?engine.pcm_direct:null);
 const fmtLine=x=>x?`${x.format}${x.valid_bits?` · ${x.valid_bits} bit validi`:''}${x.container_bits?` / contenitore ${x.container_bits} bit`:''} · ${x.rate_hz||x.rate} Hz · ${x.channels} ch`: 'N/D';
 if(pcmDirect){
   set('overview-pcm-input',report?.spdif_received?`S/PDIF ${report.spdif_received.valid_bits} bit · ${report.spdif_received.rate_hz} Hz · ${report.spdif_received.channels} ch → ALSA ${report.input_pcm.format} (${report.input_pcm.container_bits}-bit)${simulationInfo.enabled?' · simulato':''}`:cap.rate?`ALSA ${cap.format||'N/D'} · ${cap.rate} Hz · ${cap.channels??'N/D'} ch · S/PDIF non esposto`: 'N/D');
   set('overview-pcm-requested',fmtLine(report?.requested_output)|| (cap.rate?`${cap.format||'N/D'} · ${cap.rate} Hz · ${cap.channels??'N/D'} ch`:'N/D'));
   set('overview-pcm-output',report?.effective_output?fmtLine(report.effective_output)+(simulationInfo.enabled?' · simulato, non aperto':''):play.rate?`${play.format||'N/D'} · ${play.rate} Hz · ${play.channels??'N/D'} ch`:'N/D');
   const matched=report?.match_status==='simulated-match'||(cap.rate&&play.rate&&cap.rate===play.rate&&cap.format===play.format&&cap.channels===play.channels);
   const incompatible=report?.match_status==='simulated-incompatible'||(play.rate&&cap.rate&&(cap.rate!==play.rate||cap.format!==play.format||cap.channels!==play.channels));
   set('overview-pcm-match',matched?(simulationInfo.enabled?'Compatibile · simulato':'Corrispondenza ALSA'):incompatible?'INCOMPATIBILE · nessuna conversione':'Non verificato');
 }else for(const id of ['overview-pcm-input','overview-pcm-requested','overview-pcm-output','overview-pcm-match'])set(id,'N/D');
 set('overview-processing',simulationInfo.enabled?'Simulato · nessun audio reale':pcmDirect?'Non implementato nel runtime nativo':cache.status?.connected?(runtimeDsp.path_mode==='direct'?'Direct Bypass Strict in esecuzione':'Engine connesso · verificare stato runtime'):'Configurato · Engine non collegato');
 set('overview-mode-state',simulationInfo.enabled?'SIMULAZIONE':dspFormDirty?'ANTEPRIMA':configuredOnly?'CONFIGURATO':'RUNTIME');
 set('overview-source-state',simulationInfo.enabled?'Selezioni virtuali; nessun dispositivo o flusso reale.':dspFormDirty?'Anteprima dei controlli locali non salvati; il runtime non cambia.':configuredOnly?'Valori staged/configurati; frequenze runtime non disponibili.':'Periferiche e negoziazione runtime dallo status dell’Engine.');
 renderPipeline({path,output,eq,filter,mod,endpointName,configuredOnly,runtimeDsp,runtimeEngine});
 renderRackGuide();
 renderClockOverview(path);
 set('lab-config-state',simulationInfo.enabled?'SIMULATA':cache.status?.connected?'RUNTIME / STAGED':'CONFIGURATA');
 set('lab-config-eq',`${eqName} · ${profileState('eq',eq,{bypassed:direct||pcmDirect,active:eqLoaded&&runtimeEq.active===true,loaded:eqLoaded})}`);
 set('lab-config-fir',`${filterName} · ${profileState('filter',filter,{bypassed:direct||pcmDirect,active:filterActive,loaded:filterLoaded})}`);
 set('lab-config-mod',pcmDirect||output!=='dsd256'?'Non utilizzato':`${modName} · ${profileState('mod',mod,{active:modLoaded,loaded:modLoaded})}${direct?' · 1:1 senza FIR/EQ/ASRC':''}`);
 set('lab-config-nr','Prototipo MMSE log · Sandbox offline, runtime non integrato');
 if(configuredOnly){$('chain-state').textContent=simulationInfo.enabled?'Sandbox virtuale':dspFormDirty?'Anteprima configurazione':'Configurazione';$('chain-quality').textContent=simulationInfo.enabled?'Simulazione · nessun flusso audio':dspFormDirty?'Modifiche locali · non salvate':'Staged/configurato · nessuna apertura runtime';}
 else{$('chain-state').textContent='Stato runtime disponibile';$('chain-quality').textContent='Runtime e configurazione staged distinguibili';}
}
function renderDeviceSelectors(){
 const input=$('capture-endpoint-select'),output=$('playback-endpoint-select');
 if(!input||!output)return;
 const model=globalThis.ChronauraEndpoints;
 if(model){model.setInventory(cache.devices);model.setConfigured('capture',findConfiguredEndpoint('capture'));model.setConfigured('playback',findConfiguredEndpoint('playback'));captureDeviceDirty=model.dirty('capture');playbackDeviceDirty=model.dirty('playback');}
 const populate=(select,direction,dirty)=>{
   const items=endpointOptions(direction);
   const configured=findConfiguredEndpoint(direction);
   const focused=document.activeElement===select;
    const local=model?model.selection(direction):select.value;
   const signature=items.map(x=>`${x.id}\u001f${x.label}`).join('\u001e');
   // The 3-second poll must never replace options while the native select is open.
   if(focused)return;
   if(select.dataset.inventorySignature!==signature){
     select.replaceChildren();
     const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent=items.length?'Seleziona un endpoint…':'Nessun endpoint disponibile';select.append(placeholder);
     for(const item of items){const opt=document.createElement('option');opt.value=item.id;opt.textContent=item.label;select.append(opt);}
     select.dataset.inventorySignature=signature;
   }
   const selected=dirty&&[...select.options].some(o=>o.value===local)?local:configured;
   if(selected&&[...select.options].some(o=>o.value===selected))select.value=selected;else if(!dirty)select.value='';
   select.disabled=items.length===0;
 };
 populate(input,'capture',captureDeviceDirty);populate(output,'playback',playbackDeviceDirty);
 const stage=cache.config?.staged||{};const stagePending=stage.state!=='applied';
 const captureStaged=stagePending&&stage.capture_match!==undefined;
 const playbackStaged=stagePending&&stage.playback_match!==undefined;
 const runtime=cache.devices?.runtime||{};
 const captureRuntime=runtime.capture_open&&runtime.capture_device===findConfiguredEndpoint('capture');
 const playbackRuntime=runtime.playback_open&&runtime.playback_device===findConfiguredEndpoint('playback');
 set('capture-device-state',captureDeviceDirty?'Selezione modificata · non salvata':simulationInfo.enabled?'Sandbox · salvata, nessun PCM aperto':captureStaged?'Staged · da applicare':captureRuntime?'Aperta nel runtime':findConfiguredEndpoint('capture')?'Configurata · riavvio necessario':'Nessun endpoint configurato');
 set('playback-device-state',playbackDeviceDirty?'Selezione modificata · non salvata':simulationInfo.enabled?'Sandbox · salvata, nessun PCM aperto':playbackStaged?'Staged · da applicare':playbackRuntime?'Aperta nel runtime':findConfiguredEndpoint('playback')?'Configurata · riavvio necessario':'Nessun endpoint configurato');renderOverview();
}
async function saveDeviceSelection(direction){
 const isCapture=direction==='capture';const select=$(isCapture?'capture-endpoint-select':'playback-endpoint-select');
 const msgId=isCapture?'capture-device-message':'playback-device-message';
 const endpoint=select?.value;
 if(!endpoint){set(msgId,'Selezionare un endpoint enumerato prima di salvare.');return;}
 const payload=isCapture?{capture_endpoint:endpoint}:{playback_endpoint:endpoint};
 // U18 (QA-OP-01): in multicanale il salvataggio playback da Patchbay & I/O
 // deve corrispondere alla Patchbay MC in Config (e viceversa): il blocco
 // mc staged corrente (schema/layout + binding scheda+slot per canale)
 // viaggia insieme all'endpoint di root. Stereo: mcStagedBlock() e' null,
 // payload invariato byte a byte.
 if(!isCapture){const mcBlock=globalThis.ChronauraChannelMapper?.mcStagedBlock?.();if(mcBlock)payload.mc=mcBlock;}
 await applyConfigImmediately(payload,{messages:[msgId],onStaged:()=>{
   if(isCapture)captureDeviceDirty=false;else playbackDeviceDirty=false;
   if(globalThis.ChronauraEndpoints){globalThis.ChronauraEndpoints.setConfigured(direction,endpoint);globalThis.ChronauraEndpoints.clearDirty(direction);}
 }});
}
async function saveDeviceSelectionStagedOnly(direction){
 const isCapture=direction==='capture';const select=$(isCapture?'capture-endpoint-select':'playback-endpoint-select');
 const msg=$(isCapture?'capture-device-message':'playback-device-message');const endpoint=select?.value;
 if(!endpoint){msg.textContent='Selezionare un endpoint enumerato prima di salvare.';return;}
 msg.textContent='Validazione endpoint e salvataggio staged…';
 try{
   const payload=isCapture?{capture_endpoint:endpoint}:{playback_endpoint:endpoint};
   // U18: stessa corrispondenza Patchbay & I/O <-> Config anche per il solo staged.
   if(!isCapture){const mcBlock=globalThis.ChronauraChannelMapper?.mcStagedBlock?.();if(mcBlock)payload.mc=mcBlock;}
   const data=await put('/config/staged',payload);
   if(data.staged){cache.config=cache.config||{};cache.config.staged=data.staged;}
   if(isCapture)captureDeviceDirty=false;else playbackDeviceDirty=false;
   if(globalThis.ChronauraEndpoints){globalThis.ChronauraEndpoints.setConfigured(direction,endpoint);globalThis.ChronauraEndpoints.clearDirty(direction);}
   msg.textContent=data.simulation?'Periferica virtuale salvata nel Sandbox. Nessun Engine o dispositivo reale modificato.':'Periferica salvata in staged. Per attivarla: usa «Applica ora» o ferma Engine, applica e riavvia.';
   await refresh();
 }catch(e){msg.textContent=`Selezione rifiutata: ${e.message}`;}
}

function renderPhase5(data){
 const pill=$('phase5-overall'),list=$('phase5-report-list'),detail=$('phase5-detail');if(!list)return;
 const status=data?.overall_status||'NOT_RUN';if(pill){pill.textContent=status.replaceAll('_',' ');pill.className='pill '+(status==='NOT_QUALIFIED'?'warning':status==='PASS'?'good':'');}
 list.replaceChildren();
 for(const item of (data?.reports||[])){
  const row=document.createElement('div');row.className='setting';
  const left=document.createElement('span');left.textContent=item.label||item.id;
  const right=document.createElement('b');right.textContent=`${String(item.status||'NOT_RUN').replaceAll('_',' ')} · ${item.detail||''}`;
  row.append(left,right);list.append(row);
 }
 const c=data?.campaign||{};const btn=$('phase5-run');if(btn){btn.disabled=!simulationInfo.enabled||c.state==='running';btn.title=simulationInfo.enabled?'Esegue solo campagne software offline':'Attiva prima il Sandbox virtuale';}
 if(detail)detail.textContent=JSON.stringify({campaign:c,resources:data?.resource_summary,dsd:data?.dsd_summary,playback:data?.playback_summary,playback_cpu:data?.playback_summary?.cpu_benchmark,headroom:data?.headroom_summary,report_paths:data?.report_paths},null,2);
 set('phase5-message',c.message||(simulationInfo.enabled?'Sandbox attivo · pronto per la qualifica':'Per avviare la campagna attiva prima il Sandbox virtuale'));
}
async function refreshPhase5(){try{renderPhase5(await get('/phase5'));}catch(e){set('phase5-message',`Report Phase 5 non disponibili: ${e.message}`);}}
async function startPhase5(){const btn=$('phase5-run');if(btn)btn.disabled=true;set('phase5-message','Avvio della campagna offline…');try{const r=await post('/phase5/run',{});renderPhase5({...await get('/phase5'),campaign:r.campaign||{}});for(const delay of [700,2000,5000,12000,30000])setTimeout(refreshPhase5,delay);}catch(e){set('phase5-message',`Avvio rifiutato: ${e.message}`);if(btn)btn.disabled=false;}}

function renderSimEngine(session){
 const active=simulationInfo.enabled===true, state=session||{};
 const card=$('sandbox-transport-card');if(card)card.hidden=!active;
 const tag=$('sandbox-engine-state');if(tag)tag.textContent=active?String(state.engine||'stopped').toUpperCase():'SANDBOX OFF';
 const clock=state.duration_seconds>0?`${Math.floor((state.position_seconds||0)/60)}:${String(Math.floor((state.position_seconds||0)%60)).padStart(2,'0')} / ${Math.floor(state.duration_seconds/60)}:${String(Math.floor(state.duration_seconds%60)).padStart(2,'0')} · ${Math.round((state.progress||0)*100)}%`:'';
 set('sandbox-transport-state',active?`${state.engine||'stopped'} · ${state.transport||'empty'}${clock?' · '+clock:''}`:'Sandbox disattivato');
 set('sandbox-render-state',state.render?`${state.source?.path||'WAV'} → ${state.render.path} · C++`:'Nessun WAV elaborato');
 set('sandbox-dsp-state',state.render?`${state.dsp_backend||'DSP C++'} · ${state.output_frames??'N/D'} frame · ${state.sample_rate_hz??'N/D'} Hz`:'N/D');
 const sink=state.pcm_sink||{};set('sandbox-pcm-sink-state',state.render?`${sink.frames_consumed??0} frame · ${sink.blocks_consumed??0} blocchi · peak ${Number(sink.peak_fs||0).toFixed(6)} FS · RMS ${Number(sink.rms_fs||0).toFixed(6)} FS`:'Nessun frame consumato');
 if(state.transport_error)set('sandbox-engine-message',`Errore trasporto PCM: ${state.transport_error}`);
 const preview=$('sandbox-audio-preview');
 if(preview&&state.render?.path){const filename=state.render.path.split('/').pop();const src=`${API}/virtual-dac-lab/renders/${encodeURIComponent(filename)}`;if(preview.dataset.source!==src){preview.pause();preview.removeAttribute('src');preview.src=src;preview.dataset.source=src;preview.load();}}
 const running=state.engine==='running',loaded=!!state.render;
 for(const id of ['sandbox-engine-load','sandbox-engine-play','sandbox-engine-pause','sandbox-engine-route'])if($(id))$(id).disabled=!active||!running;
 if($('sandbox-engine-play'))$('sandbox-engine-play').disabled=!active||!running||!loaded||state.transport==='playing';
 if($('sandbox-engine-pause'))$('sandbox-engine-pause').disabled=!active||state.transport!=='playing';
 if($('sandbox-engine-play'))$('sandbox-engine-play').title=state.transport==='ended'?'Riparte dall’inizio':'Avvia o riprende la sessione';
 if($('sandbox-engine-stop'))$('sandbox-engine-stop').disabled=!active||state.engine==='stopped';
 if($('sandbox-engine-start'))$('sandbox-engine-start').disabled=!active||running;
 if($('sandbox-engine-restart'))$('sandbox-engine-restart').disabled=!active;
}
async function refreshSimEngine(){if(!simulationInfo.enabled){renderSimEngine(null);return;}try{renderSimEngine(await get('/simulation/engine'));}catch(e){set('sandbox-engine-message',`Sessione Sandbox non disponibile: ${e.message}`);}}
setInterval(()=>{if(simulationInfo.enabled)refreshSimEngine();},500);
async function sandboxEngineAction(action,payload={}){
 const msg=$('sandbox-engine-message'),preview=$('sandbox-audio-preview');if(msg)msg.textContent=`${action}…`;
 // Request browser playback synchronously in the click gesture before awaiting the API.
 const browserPlay=action==='play'&&preview?preview.play().catch(()=>null):null;
 try{const r=await post(`/simulation/engine/${action}`,payload);renderSimEngine(r.session);if(browserPlay)await browserPlay;if(preview){if(action==='pause')preview.pause();else if(action==='stop'||action==='restart'){preview.pause();try{preview.currentTime=0;}catch{}}}if(msg)msg.textContent=action==='load'?'WAV elaborato dalla catena DSP C++ offline; PCM32 verificato per il sink virtuale. Anteprima browser separata.':`Operazione ${action} completata · consumo PCM virtuale, nessun device audio aperto.`;return r.session;}
 catch(e){if(action==='play'&&preview)preview.pause();if(msg)msg.textContent=`Operazione ${action} rifiutata: ${e.message}`;throw e;}
}
function renderPatchbay(data){cache.patchbay=data;const graph=data?.graph||{},validation=data?.validation||{},runtime=data?.runtime||{};const src=$('patchbay-source'),dst=$('patchbay-destination');if(!src||!dst)return;const fill=(select,direction,selected)=>{const old=select.value;select.replaceChildren();for(const item of endpointOptions(direction)){const option=document.createElement('option');option.value=item.id;option.textContent=item.label;select.append(option);}select.value=[...select.options].some(o=>o.value===(selected||old))?(selected||old):'';};fill(src,'capture',graph.source?.endpoint_id);fill(dst,'playback',graph.destination?.endpoint_id);if(graph.source?.sample_rate)$('patchbay-rate').value=String(graph.source.sample_rate);set('patchbay-state',validation.valid?'Grafo valido · staged':(validation.errors||[]).length?'Grafo non valido':'In attesa');const lines=[...(validation.errors||[]).map(x=>'ERRORE: '+x),...(validation.warnings||[]).map(x=>'NOTA: '+x)];if(!lines.length)lines.push(data?.note||'Grafo non ancora validato.');set('patchbay-validation',lines.join(' · '));const sim=!!data?.simulation;$('patchbay-apply').disabled=!(sim&&validation.valid);$('patchbay-stop').disabled=!(sim&&runtime.active);set('patchbay-runtime-state',runtime.active?'ATTIVO · runtime virtuale Sandbox · nessun audio reale':(sim?'INATTIVO · Sandbox pronto':'Runtime nativo non modificato · attiva Sandbox per provare Apply'));}
function renderDevices(data){cache.devices=data;const host=$('devices-list');if(!host)return;host.replaceChildren();const cards=data?.cards||[];set('devices-count',`${cards.length} schede audio · scansione ${data?.scan_status||'N/D'} · ${data?.timestamp||'orario N/D'}`);set('devices-scan-mode',data?.scan_mode||'N/D');set('devices-pcm-probe',data?.pcm_opened===false?'Nessun PCM aperto':'Verifica non disponibile');set('devices-note',data?.note||'');if(data?.simulation===true)set('devices-pcm-probe','Sandbox · nessun PCM aperto');if(!cards.length){const empty=document.createElement('p');empty.className='mutedline';empty.textContent=data?.scan_status==='unavailable'?'Inventario ALSA non disponibile: impossibile leggere /proc/asound/cards e /proc/asound/pcm. Verificare il servizio Studio, i permessi e l esposizione ALSA del sistema.':data?.scan_status==='partial'?'Inventario ALSA parziale: una delle sorgenti /proc/asound non è leggibile. Controllare la nota diagnostica sopra.':'Nessuna scheda ALSA rilevata in /proc/asound/cards. Verificare che le periferiche siano collegate e riconosciute dal kernel.';host.append(empty);return;}for(const card of cards){const panel=document.createElement('article');panel.className='card device-card';const head=document.createElement('div');head.className='cardhead';const title=document.createElement('h2');title.textContent=card.simulated?`${card.name||card.id} · dispositivo virtuale`:card.driver==='WASAPI'?`${card.name||card.id} · endpoint ${card.index}`:`${card.name||card.id} · card ${card.index}`;const tag=document.createElement('span');tag.className='tag neutral';tag.textContent=card.simulated?'SIMULATA':card.driver==='WASAPI'?'WASAPI':card.usb?'USB':'ALSA';head.append(title,tag);panel.append(head);const rows=[[card.driver==='WASAPI'?'IMMDevice ID':'ALSA ID / driver',`${card.id} · ${card.driver||'N/D'}`],['Identità stabile',card.identity||'N/D'],['Forza identità',card.identity_strength||'N/D']];if(card.usb){rows.push(['USB VID:PID',`${card.vid}:${card.pid}`],['Prodotto USB',[card.manufacturer,card.product].filter(Boolean).join(' · ')||'N/D'],['Seriale USB',card.serial||'Non esposto']);}for(const [label,value] of rows){const row=document.createElement('div');row.className='setting';const a=document.createElement('span');a.textContent=label;const b=document.createElement('b');b.textContent=value;row.append(a,b);panel.append(row);}const endpoints=document.createElement('div');endpoints.className='device-endpoints';const sub=document.createElement('h3');sub.textContent=card.simulated?'Endpoint virtuali':card.driver==='WASAPI'?'Endpoint WASAPI':'Endpoint PCM';endpoints.append(sub);for(const ep of (card.endpoints||[])){const row=document.createElement('div');row.className='device-endpoint';const name=document.createElement('b');name.textContent=ep.id;const direction=document.createElement('span');direction.textContent=(ep.directions||[]).join(' + ')||'direzione non dichiarata';row.append(name,direction);const flags=[];if(ep.configured_capture)flags.push('Ingresso attivo da config');if(ep.configured_playback)flags.push('Uscita attiva da config');if(ep.staged_capture)flags.push('Ingresso staged');if(ep.staged_playback)flags.push('Uscita staged');if(ep.runtime_capture_open)flags.push('Capture aperto');if(ep.runtime_playback_open)flags.push('Playback aperto');if(flags.length){const state=document.createElement('small');state.textContent=flags.join(' · ');row.append(state);}endpoints.append(row);}if(!(card.endpoints||[]).length){const noep=document.createElement('p');noep.className='mutedline';noep.textContent=card.simulated?'Nessun endpoint virtuale per questa direzione.':card.driver==='WASAPI'?'Nessun endpoint disponibile per questa direzione.':'Nessun endpoint PCM esposto in /proc/asound/pcm.';endpoints.append(noep);}panel.append(endpoints);host.append(panel);}}

function renderEngine(status){cache.status=status;const connected=!!status.connected;stateDot(apiReachable,connected);
  if(!connected){set('metric-engine','Non collegato');set('metric-engine-foot','In attesa di status.json 2.3');set('metric-input','N/D');set('metric-input-foot','Richiede engine attivo · dettagli in Ingresso');set('thread-scheduler-state','N/D');set('thread-topology','N/D');set('thread-capture','N/D');set('thread-dsp','N/D');set('thread-control','N/D');set('thread-isolation','N/D');set('thread-load-telemetry','Non misurato');set('thread-placement-note','Affinità CPU non disponibili finché l’engine non pubblica lo status.');$('chain-state').textContent='Engine non collegato';$('chain-quality').textContent='Solo configurazione workspace';renderOverview();return;}
 const e=status.engine||{},eng=e.engine||{},cap=e.capture||{},play=e.playback||{},dsp=e.dsp||{},f=dsp.filter||{};
 $('live-dither').value=dsp.dither_mode||(dsp.dither_enabled===false?'off':'tpdf');$('live-eq').value=dsp.eq?.active?'on':'off';$('live-eq-auto').value=dsp.eq?.auto_headroom===false?'off':'on';if(dsp.gain?.manual_db!==undefined)$('live-gain').value=dsp.gain.manual_db;const activeFilter=dsp.filter?.name;if(activeFilter&&[...$('live-filter').options].some(o=>o.value===activeFilter))$('live-filter').value=activeFilter;
 const ack=e.control?.last_ack;if(pendingLiveControl&&ack&&Number(ack.seq)>=pendingLiveControl.sequence){const msg=$('live-msg');msg.textContent=ack.ok?`Applicato · ${ack.message||pendingLiveControl.cmd}`:`Comando non applicato · ${ack.code||'errore'}: ${ack.message||''}`;msg.dataset.state=ack.ok?'applied':'failed';pendingLiveControl=null;}
 const placement=(e.startup||{}).thread_placement||{};
 const topology=placement.topology||{},isolation=placement.isolation||{};
 const allowed=Array.isArray(topology.allowed_logical_cpus)?topology.allowed_logical_cpus.length:topology.online_logical_cpus;
 set('thread-scheduler-state',`${placement.state||'N/D'} · ${placement.profile||'profilo N/D'}`);
 set('thread-topology',`${allowed??'N/D'} CPU logiche consentite · ${topology.allowed_physical_cores??'N/D'} core fisici · topologia ${topology.topology_state||'N/D'}`);
 const roleText=(name,cpu,scheduler)=>{
  const role=placement[name]||{},planned=role.planned_cpu??placement[cpu];
  const cpus=Array.isArray(role.effective_cpu_ids)?role.effective_cpu_ids:[];
  const effective=cpus.length>8?`${cpus.slice(0,8).join(', ')} … (+${cpus.length-8})`:cpus.length?cpus.join(', '):'N/D';
  const effectiveScheduler=role.effective_scheduler||placement[scheduler]||'N/D';
  const requestedScheduler=role.requested_scheduler||'N/D';
  const requestedPriority=role.requested_priority??'N/D',effectivePriority=role.effective_priority??'N/D';
  const plannedText=planned===-1?(role.requested_cpu===-1?'non vincolata':'non disponibile'):planned??'N/D';
  const error=role.error?` · errore: ${role.error}`:'';
  const threadId=role.thread_id?` · TID ${role.thread_id}`:'';
  return `CPU pianificata ${plannedText} · effettiva ${effective} · affinity ${role.affinity_state||'N/D'} · policy ${requestedScheduler} -> ${effectiveScheduler} (${role.scheduler_state||'N/D'}) · prio ${requestedPriority} -> ${effectivePriority}${threadId}${error}`;
 };
 set('thread-capture',roleText('capture','capture_cpu','capture_scheduler'));
 set('thread-dsp',roleText('dsp','dsp_cpu','dsp_scheduler'));
 set('thread-control',roleText('control','control_cpu','control_scheduler'));
 set('thread-isolation',`${isolation.dsp_cpu_state||'N/D'} · IRQ ${isolation.irq_affinity_state||'N/D'}`);
 set('thread-load-telemetry','Non misurato per core o stadio · nessun dato sintetico');
 set('thread-placement-note',placement.note||'Affinità thread non pubblicata; verificare interrupt e kernel worker sul dispositivo.');
 set('metric-engine',eng.state||'Online');set('metric-engine-foot',`PID ${eng.pid??'N/D'} · ${eng.version||'runtime'}`);
  const ir=cap.negotiated||{};set('metric-input',ir.rate?`${(ir.rate/1000).toFixed(1)} kHz`:'N/D');set('metric-input-foot',`${ir.format||'N/D'} · ${ir.channels??'N/D'} canali · dettagli in Ingresso`);
 if(f.name){set('metric-filter',filterLabel(f.name));set('metric-filter-foot',`${f.oversampling||'?'}× · runtime · ${f.name}`)}
 set('chain-input',`${ir.rate?ir.rate+' Hz':'N/D'} · ${cap.pcm_state||'N/D'}`);set('chain-fir',['direct','pcm_direct'].includes(dsp.path_mode)?'Direct · nessun FIR':filterLabel(f.name));set('chain-mod',['direct','pcm_direct'].includes(dsp.path_mode)?'Nessun modulatore':(eng.output_mode==='dsd256'?(eng.dsd_modulator_label||profileLabel(eng.dsd_modulator)):(eng.output_mode||'PCM'))); const po=play.negotiated||{};set('chain-output',`${po.rate?po.rate+' Hz':'N/D'} · ${po.format||'N/D'}`);$('chain-state').textContent='Stato runtime disponibile';$('chain-quality').textContent='Dati letti da status.json';
 set('input-rate',ir.rate?`${ir.rate} Hz`:'N/D');set('input-format',ir.format||'N/D');set('input-channels',ir.channels??'N/D');const ce=cap.errors||{};set('input-errors',`${ce.xruns??'N/D'} / ${ce.timeouts??'N/D'} / ${ce.overflows??'N/D'}`);
 // GUI-05: Direct input rate — expected (select, payload unchanged) vs the REAL
 // negotiated capture rate already published in /status. Engine stopped => the
 // negotiated rate is honestly "not read", never invented; true auto-lock to
 // the source (CD 44.1 / TV 48) needs an Engine/ALSA check on VM42.
 { const neg=$('capture-rate-negotiated'); if(neg){ const expected=$('capture-rate')?.selectedOptions?.[0]?.textContent?.trim()||'N/D';
   neg.textContent=ir.rate?`Frequenza negoziata reale (Engine): ${ir.rate} Hz · attesa: ${expected}`:'Frequenza negoziata reale: non letta (Engine fermo). L\'auto-aggancio alla sorgente (CD 44.1, TV 48, …) richiede verifica Engine/ALSA su VM42: qui si dichiara solo l\'attesa, mai inventata.'; } }
 set('output-rate',po.rate?`${po.rate} Hz`:'N/D');set('output-format',po.format||'N/D');set('output-channels',po.channels??'N/D');const pe=play.errors||{};set('output-errors',`${pe.xruns??'N/D'} / ${pe.input_underruns??'N/D'}`);
 set('dsp-output-mode',eng.output_mode||'N/D');set('dsp-profile',['direct','pcm_direct'].includes(dsp.path_mode)?'Nessun modulatore':(eng.dsd_modulator_label||profileLabel(eng.dsd_modulator)));set('dsp-eq-config',dsp.eq?.label||eqLabel(dsp.eq?.profile));set('dsp-eq-state',dsp.eq?.active?'Attiva nel runtime':dsp.eq?.loaded?'Caricata · non attiva':'Non caricata / non disponibile'); set('dsp-filter-config',filterLabel(f.name));set('dsp-filter-size',f.total_taps?`${f.oversampling} × ${f.taps_per_phase} (${f.total_taps} tap)`:'N/D');set('dsp-filter-delay',fmt(f.delay_ms,'ms'));set('dsp-headroom',fmt(dsp.gain?.effective_db,'dB effettivi'));set('dsp-sample-integrity',dsp.sample_integrity||'N/D');set('dsp-clock-integrity',`${dsp.clock_integrity||'N/D'}${dsp.drift?.clock_monitor_enabled&&dsp.drift?.estimated_ppm!==null?` · ${fmt(dsp.drift.estimated_ppm,'ppm')}`:''}`);
 const tm=dsp.timing||{};set('timing-block-budget',fmt(tm.block_budget_ms,'ms'));set('timing-dsp',`${fmt(tm.dsp_mean_ms,'ms')} / ${fmt(tm.dsp_max_ms,'ms')}`);set('timing-dsd',`${fmt(tm.dsd_encode_pack_mean_ms,'ms')} / ${fmt(tm.dsd_encode_pack_max_ms,'ms')}`);set('timing-audio',`${fmt(tm.audio_write_mean_ms??tm.alsa_write_mean_ms,'ms')} / ${fmt(tm.audio_write_max_ms??tm.alsa_write_max_ms,'ms')}`);set('timing-deadlines',tm.compute_deadline_misses===undefined?'N/D':String(tm.compute_deadline_misses));set('timing-window',tm.window_blocks===undefined?'N/D':String(tm.window_blocks));
 const peakIn=cap.measured?.peak_dbfs;const peakOut=play.measured?.peak_dbfs;set('lab-input-peak',peakIn?JSON.stringify(peakIn):'N/D');set('lab-output-peak',peakOut?JSON.stringify(peakOut):'N/D');renderVuMeters(peakIn,peakOut);set('lab-clips',fmt(dsp.gain?.clips));set('lab-drift',fmt(dsp.drift?.estimated_ppm??dsp.drift?.ratio_ppm,'ppm'));renderOverview();
}
function renderTelemetry(t){cache.telemetry=t;set('metric-cpu',fmt(t.host_cpu_total?.value,'%'));set('metric-cpu-foot','CPU host totale · non solo engine');set('host-cpu',fmt(t.host_cpu_total?.value,'%'));set('dsp-load',fmt(t.engine_dsp_load?.value,'%'));set('dsp-gap',fmt(t.max_gap?.value,'ms'));set('xrun-count',fmt(t.xruns?.value));set('fifo-fill',fmt(t.fifo_fill_ms?.value,'ms'));set('clock-drift',fmt(t.clock_drift?.value,'ppm'));set('telemetry-state',t.engine_status_present?.value?'Engine':'Host');
 const cores=t.host_cpu_per_core?.value||[],threads=t.engine_cpu_per_thread?.value||[];
 const coreText=cores.length?cores.map(x=>`CPU ${x.cpu_id} ${x.utilization_pct}%`).join(' · '):(t.host_cpu_per_core?.state==='not-measured'?'Non misurato nel Sandbox':t.host_cpu_per_core?.state==='not-supported'?'Non supportato su questa piattaforma':t.host_cpu_per_core?.state==='sampling-or-unavailable'?'In attesa di un secondo campione':'N/D');
 const threadText=threads.length?threads.map(x=>`${x.role} ${x.utilization_pct}%`).join(' · '):(t.engine_cpu_per_thread?.state==='not-measured'?'Non misurato nel Sandbox':t.engine_cpu_per_thread?.state==='not-supported'?'Non supportato su questa piattaforma':t.engine_cpu_per_thread?.state==='sampling-or-unavailable'?'TID non disponibili o in attesa di campione':'N/D');
 set('thread-load-telemetry',`Core logici: ${coreText} · Thread Engine: ${threadText}`);window.ChronauraPlayerHome?.syncBadge?.();renderOverview();}

function cpuConfiguredValue(key,fallback){return cache.config?.staged?.[key]??cache.config?.configured?.[key]?.value??fallback;}
function renderCpuSchedulerControls(){
 const placement=cache.status?.engine?.startup?.thread_placement||{},topology=placement.topology||{};
 // Engine-stopped fallback: senza thread_placement pubblicato dal motore i
 // selettori restano vuoti (bug operatore di ieri). Usiamo le CPU logiche
 // dell'host Studio (capabilities) come opzioni; verifica vera all'avvio Engine.
 let allowed=Array.isArray(topology.allowed_logical_cpus)?topology.allowed_logical_cpus:[];
 if(!allowed.length){const n=Number(cache.capabilities?.cpu?.logical_cpus||0);if(n>0)allowed=Array.from({length:n},(_,i)=>i);}
 const selectors=[['cpu-capture','cpu_capture','auto'],['cpu-dsp','cpu_dsp','auto'],['cpu-control','cpu_control','auto']];
 if(!cpuSchedulerFormDirty)for(const [id,key,fallback] of selectors){
  const select=$(id);if(!select)continue;
  const current=String(cpuConfiguredValue(key,fallback));
  select.replaceChildren();
  for(const [value,label] of [['auto','Auto'],['-1','Nessuna affinità']]){const option=document.createElement('option');option.value=value;option.textContent=label;select.append(option);}
  for(const cpu of allowed){const option=document.createElement('option');option.value=String(cpu);option.textContent=`CPU ${cpu}`;select.append(option);}
  if(![...select.options].some(option=>option.value===current)){const option=document.createElement('option');option.value=current;option.textContent=`${current==='auto'?'Auto':`CPU ${current}`} · topologia non verificata`;select.append(option);}
  select.value=current;
 }
 if(!cpuSchedulerFormDirty){
  $('cpu-capture-priority').value=String(cpuConfiguredValue('rt_capture',0));
  $('cpu-dsp-priority').value=String(cpuConfiguredValue('rt_dsp',0));
 }
 const disabled=simulationInfo.enabled===true;
 for(const id of ['cpu-capture','cpu-dsp','cpu-control','cpu-capture-priority','cpu-dsp-priority','cpu-scheduler-save','cpu-scheduler-validate','cpu-scheduler-apply'])if($(id))$(id).disabled=disabled;
 const staged=cache.config?.staged||{};
 const hasCpuStaged=['cpu_capture','cpu_dsp','cpu_control','rt_capture','rt_dsp'].some(key=>Object.prototype.hasOwnProperty.call(staged,key));
 $('cpu-scheduler-apply').disabled=disabled||!hasCpuStaged;
 $('cpu-scheduler-rollback').disabled=disabled||staged.cpu_rollback_state!=='available';
}

function cpuSchedulerFormValues(){
 return {cpu_capture:$('cpu-capture').value,cpu_dsp:$('cpu-dsp').value,cpu_control:$('cpu-control').value,
  rt_capture:$('cpu-capture-priority').value,rt_dsp:$('cpu-dsp-priority').value};
}

async function validateCpuScheduler(values=cpuSchedulerFormValues()){
 const result=await post('/cpu-scheduler/validate',values);
 const messages=[...(result.errors||[]).map(x=>`ERRORE: ${x}`),...(result.warnings||[]).map(x=>`NOTA: ${x}`)];
 if(!messages.length)messages.push(result.applicable?'Configurazione valida e applicabile':'Configurazione valida; applicabilità non ancora verificata');
 set('cpu-scheduler-message',messages.join(' · '));
 return result;
}

async function saveCpuScheduler(){
 const values=cpuSchedulerFormValues(),message=$('cpu-scheduler-message');
 if(message)message.textContent='Validazione configurazione CPU…';
 try{
  const validation=await validateCpuScheduler(values);
  if(!validation.valid)return;
  const result=await put('/config/staged',values);
  cache.config=cache.config||{};cache.config.staged=result.staged;
  cpuSchedulerFormDirty=false;renderCpuSchedulerControls();
  set('cpu-scheduler-message',`Configurazione CPU staged · non applicata${validation.applicable?'':' · applicabilità da verificare'}`);
 }catch(error){set('cpu-scheduler-message',`Salvataggio CPU rifiutato: ${error.message}`);}
}

async function applyCpuScheduler(){
 try{
  const validation=await validateCpuScheduler({});
  if(!validation.valid||!validation.applicable){set('cpu-scheduler-message','Apply bloccato: configurazione CPU non valida o non applicabile.');return;}
  const result=await post('/cpu-scheduler/apply',{});
  const warning=result.stdout||result.stderr||'';
  set('cpu-scheduler-message',`Configurazione CPU applicata al file · Engine non avviato; avvio esplicito richiesto${warning?` · ${warning}`:''}`);
  await refresh();
 }catch(error){set('cpu-scheduler-message',`Apply CPU rifiutato: ${error.message}`);}
}

async function rollbackCpuScheduler(){
 try{
  const result=await post('/cpu-scheduler/rollback',{});
  const warning=result.stdout||result.stderr||'';
  cpuSchedulerFormDirty=false;
  set('cpu-scheduler-message',`Configurazione CPU precedente ripristinata · riavvio Engine richiesto${warning?` · ${warning}`:''}`);
  await refresh();
 }catch(error){set('cpu-scheduler-message',`Rollback CPU rifiutato: ${error.message}`);}
}
function renderCapabilities(c){cache.capabilities=c;const cpu=c.cpu||{},isa=cpu.isa||{},plat=c.platform||{},audio=c.audio||{};set('system-os',val(plat.os));set('system-cpu',val(cpu.model));set('system-arch',val(plat.architecture));set('system-threads',fmt(cpu.logical_cpus,'thread'));const osText=String(val(plat.os)||'');
 const inventory=audio.inventory_label?.value||( /windows/i.test(osText) ? 'WASAPI/MMDevice: probe non eseguito' : (audio.alsa_proc_available?.value?'ALSA rilevate':'ALSA non disponibili'));
 set('system-audio-inventory',inventory);set('platform-pill',val(plat.os)||'Linux host');for(const [id,key] of [['isa-sse2','sse2'],['isa-sse41','sse4.1'],['isa-sse42','sse4.2'],['isa-avx','avx'],['isa-avx2','avx2'],['isa-fma','fma']])set(id,isa[key]?.value===true?'Presente':isa[key]?.value===false?'Assente':'N/D');}
const VU_MIN_DB=-60,VU_MAX_DB=0;
function vuDbText(v){const n=Number(v);if(!Number.isFinite(n))return 'N/D';if(n<=-199)return '−∞ dBFS';return `${n.toFixed(1)} dBFS`;}
function vuAngle(db){const n=Number(db);const clamped=Number.isFinite(n)?Math.max(VU_MIN_DB,Math.min(VU_MAX_DB,n)):VU_MIN_DB;return (-45+((clamped-VU_MIN_DB)/(VU_MAX_DB-VU_MIN_DB))*90)*Math.PI/180;}
function drawVuNeedle(ctx,cx,cy,length,db,color,width){const a=vuAngle(db);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineCap='round';ctx.beginPath();ctx.moveTo(cx-Math.sin(a)*length*.12,cy+Math.cos(a)*length*.12);ctx.lineTo(cx+Math.sin(a)*length,cy-Math.cos(a)*length);ctx.stroke();}
function drawVuMeter(canvasId,label,inDb,outDb){
 const canvas=$(canvasId);if(!canvas)return;const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height,cx=w/2,cy=h*.94,r=Math.min(w*.38,h*.78);
 ctx.clearRect(0,0,w,h);ctx.fillStyle='#070d17';ctx.fillRect(0,0,w,h);
 ctx.strokeStyle='#1a2a40';ctx.lineWidth=1;
 for(let k=1;k<4;k++){const y=h*k/4;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
 ctx.strokeStyle='#91a4bf';ctx.lineWidth=1;
 for(const tick of [-60,-40,-20,-10,-3,0]){const a=vuAngle(tick),x1=cx+Math.sin(a)*r,y1=cy-Math.cos(a)*r,x2=cx+Math.sin(a)*(r+11),y2=cy-Math.cos(a)*(r+11);ctx.strokeStyle=tick>=0?'#f6a96b':'#7890ad';ctx.lineWidth=tick===0?2:1;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.fillStyle=tick>=0?'#f6a96b':'#7890ad';ctx.font='10px sans-serif';ctx.textAlign='center';ctx.fillText(tick===0?'0':String(tick),cx+Math.sin(a)*(r+24),cy-Math.cos(a)*(r+24)+4);}
 ctx.font='bold 11px sans-serif';ctx.textAlign='left';ctx.fillStyle='#57d6b1';ctx.fillText('IN',14,18);ctx.fillStyle='#f6a96b';ctx.fillText('OUT',14,32);
 ctx.textAlign='right';ctx.fillStyle='#7890ad';ctx.font='bold 12px sans-serif';ctx.fillText(label,w-14,18);
 drawVuNeedle(ctx,cx,cy,r*.97,inDb,'#57d6b1',3);
 drawVuNeedle(ctx,cx,cy,r*.74,outDb,'#f6a96b',2);
 ctx.fillStyle='#91a4bf';ctx.beginPath();ctx.arc(cx,cy,8,0,Math.PI*2);ctx.fill();
 ctx.fillStyle='#7890ad';ctx.font='10px sans-serif';ctx.textAlign='center';ctx.fillText('dBFS',cx,h*.82);
 ctx.textAlign='left';
}
let vuEnabled=true,lastVuPeakIn=null,lastVuPeakOut=null;
try{vuEnabled=localStorage.getItem('chronaura-vu-enabled')!=='0';}catch{}
function setVuEnabled(enabled){
 vuEnabled=enabled;try{localStorage.setItem('chronaura-vu-enabled',enabled?'1':'0');}catch{}
 const panel=$('vu-panel');if(panel)panel.hidden=!enabled;
 const btnEnable=$('vu-enable'),btnDisable=$('vu-disable');
 if(btnEnable)btnEnable.disabled=enabled;if(btnDisable)btnDisable.disabled=!enabled;
 set('vu-state',enabled?'ON':'OFF');
 set('vu-note',enabled?'VU-meter attivi: lancette dai picchi Engine già esposti (dBFS per canale); nessun nuovo tap.':'VU-meter disattivati: pannello nascosto e rendering fermato. Le misure numeriche di picco restano disponibili in «Misure runtime».');
 if(enabled)renderVuMeters(lastVuPeakIn,lastVuPeakOut);
 else{set('vu-left-in','N/D');set('vu-left-out','N/D');set('vu-right-in','N/D');set('vu-right-out','N/D');
  for(const n of (vuMcChannelNames()||[])){set(`vu-mc-${n}-in`,'N/D');set(`vu-mc-${n}-out`,'N/D');}}
}
// Scene map (mock UI, GUI-01): top-down speaker points sized by the output
// peaks already exposed by the Engine (same pair the VU meters read). Only
// FL/FR have data today; every other logical channel is honestly N/D and the
// matrix plan is the predisposition from ChronauraChannelMapper — no
// coefficients, no backend route, no invented telemetry.
const SCENE_SPEAKERS=[
 {id:'fl',label:'FL',angle:-30,peak:0},{id:'fr',label:'FR',angle:30,peak:1},
 {id:'c',label:'C',angle:0,peak:null},{id:'sl',label:'SL',angle:-110,peak:null},
 {id:'sr',label:'SR',angle:110,peak:null},{id:'lrs',label:'Lrs',angle:-150,peak:null},
 {id:'rrs',label:'Rrs',angle:150,peak:null},{id:'lfe',label:'LFE',angle:0,peak:null,lfe:true}];
// Convergence targets (mock UI): mirror of the formats already predisposed in
// ChronauraChannelMapper.FORMATS. The Scene selector writes only that same
// model (single source of truth); excluded speakers stay as dimmed reference.
const SCENE_TARGET_MAP={
 stereo:['fl','fr'],'2.1':['fl','fr','lfe'],'2.2':['fl','fr','lfe'],
 '3.0':['fl','fr','c'],
 '3.1':['fl','fr','c','lfe'],'3.2':['fl','fr','c','lfe'],'4.0':['fl','fr','sl','sr'],
 '4.1':['fl','fr','sl','sr','lfe'],'4.2':['fl','fr','sl','sr','lfe'],
 '5.0':['fl','fr','c','sl','sr'],
 '5.1':['fl','fr','c','sl','sr','lfe'],'5.2':['fl','fr','c','sl','sr','lfe'],
 '6.1':['fl','fr','c','sl','sr','lfe'],
 '7.0':['fl','fr','c','sl','sr','lrs','rrs'],
 '7.1':['fl','fr','c','sl','sr','lrs','rrs','lfe']};
const SCENE_TARGET_LABELS={
 stereo:'2.0 · FL · FR','2.1':'2.1 · FL · FR · LFE','2.2':'2.2 · FL · FR · LFE1 · LFE2',
 '3.0':'3.0 · FL · FR · C',
 '3.1':'3.1 · FL · FR · C · LFE','3.2':'3.2 · FL · FR · C · LFE1 · LFE2',
 '4.0':'4.0 · FL · FR · SL · SR',
 '4.1':'4.1 · FL · FR · SL · SR · LFE','4.2':'4.2 · FL · FR · SL · SR · LFE1 · LFE2',
 '5.0':'5.0 · FL · FR · C · SL · SR',
 '5.1':'5.1 · FL · FR · C · SL · SR · LFE','5.2':'5.2 · FL · FR · C · SL · SR · LFE1 · LFE2',
 '6.1':'6.1 · FL · FR · C · SL · SR · Cs · LFE',
 '7.0':'7.0 · FL · FR · C · SL · SR · Lrs · Rrs',
 '7.1':'7.1 · FL · FR · C · SL · SR · Lrs · Rrs · LFE'};
function sceneActiveTargets(){
 const sel=$('scene-format')?.value||'stereo';
 return SCENE_TARGET_MAP[sel]||SCENE_TARGET_MAP.stereo;
}
function syncSceneTargetLabel(){
 const sel=$('scene-format')?.value||'stereo';
 set('scene-targets',`Destinazioni attive: ${SCENE_TARGET_LABELS[sel]||SCENE_TARGET_LABELS.stereo} · predisposizione locale, nessun backend.`);
}
// The Scene is the multichannel instrument: it becomes active only when the
// existing Channel Mapper inputStream declares a detected track with >2
// channels. Stereo/no-signal states stay explicitly waiting (no fake energy
// or barycentre); VU and Signal Path Analyzer remain the stereo instruments.
function sceneMultichannelActive(){
 try{const s=window.ChronauraChannelMapper?.state();const i=s?.inputStream||{};
  return i.detected===true&&Number(i.channels)>2;}catch{return false;}
}
function syncSceneActivation(active){
 set('scene-state',active?'MULTICANALE · MOCK UI':'IN ATTESA · STEREO/N-D');
 set('scene-target-note',active?'Traccia multicanale rilevata: usa «Convergi a» per scegliere le destinazioni; i canali esclusi restano attenuati e fuori dal baricentro.':'Scena attiva solo con una traccia multicanale (>2 canali): con ingresso stereo resta in attesa, senza energia o baricentro inventati. VU e Analyzer gestiscono lo stereo.');
}
// MC-GUI-01 (14-12-2026): real staged coefficients from matrixPlan()
// (specchio mc_router via forcedDestinationMatrix/UI identity). plan text
// declares the matrix when present, explicit reason when null; arrow
// width follows |coefficient| for that destination channel.
function scenePlanText(plan){
 const c=plan.coefficients||{};
 const head=`Matrice ${plan.matrixMode} · ${plan.action} (${plan.inputChannels} → ${plan.outputChannels} canali): ${plan.note}`;
 if(c.matrix&&c.destNames) return `${head} Coefficienti ${c.kind} ${c.destNames.length}x${(c.sourceNames||[]).length} (${c.destNames.join(', ')} ← ${(c.sourceNames||[]).join(', ')}): ${c.reason}. Frecce: spessore ∝ |coefficiente|.`;
 return `${head} Coefficienti non dichiarati: ${c.reason||'nessun piano matrice'}.`;
}
function sceneCoeffWidth(id){
 try{const c=window.ChronauraChannelMapper?.matrixPlan()?.coefficients;if(!c?.matrix||!c.destNames)return 2;
  const ids={fl:'FL',fr:'FR',c:'C',sl:'SL',sr:'SR',lrs:'Lrs',rrs:'Rrs',lfe:'LFE'};
  const i=c.destNames.indexOf(ids[id]);if(i<0)return 2;
  const m=Math.max(...c.matrix[i].map(v=>Math.abs(Number(v)||0)),0);
  return 1+3*Math.min(1,m);}catch{return 2;}
}
function renderSceneMap(peakIn,peakOut){
 const canvas=$('scene-map');if(!canvas)return;const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
 const multichannel=sceneMultichannelActive();syncSceneActivation(multichannel);
 ctx.clearRect(0,0,w,h);ctx.fillStyle='#070d17';ctx.fillRect(0,0,w,h);
 if(!multichannel){
  ctx.strokeStyle='#1a2a40';ctx.lineWidth=1;
  for(let k=1;k<4;k++){const y=h*k/4;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
  const cx=w/2,cy=h*.58,R=Math.min(w*.38,h*.42);
  ctx.beginPath();ctx.arc(cx,cy,R,0,Math.PI*2);ctx.stroke();
  ctx.fillStyle='#7890ad';ctx.font='bold 16px sans-serif';ctx.textAlign='center';
  ctx.fillText('IN ATTESA DI TRACCIA MULTICANALE',cx,cy-8);
  ctx.font='12px sans-serif';ctx.fillText('Scena attiva solo con ingresso >2 canali · stereo: VU e Analyzer',cx,cy+18);
  ctx.fillStyle='#57d6b1';ctx.beginPath();ctx.arc(cx,cy+44,5,0,Math.PI*2);ctx.fill();
  ctx.fillStyle='#7890ad';ctx.fillText('LISTENER',cx,cy+64);
  ctx.textAlign='left';set('scene-baricentro','N/D · in attesa multicanale');syncSceneTargetLabel();
  try{const plan=window.ChronauraChannelMapper?.matrixPlan();if(plan)set('scene-plan',scenePlanText(plan));}catch{}
  return;
 }
 ctx.strokeStyle='#1a2a40';ctx.lineWidth=1;
 for(let k=1;k<4;k++){const y=h*k/4;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
 const cx=w/2,cy=h*.58,R=Math.min(w*.38,h*.42);
 ctx.strokeStyle='#1a2a40';ctx.beginPath();ctx.arc(cx,cy,R,0,Math.PI*2);ctx.stroke();
 const outPair=Array.isArray(peakOut)?peakOut:[];
 const active=new Set(sceneActiveTargets());
 const pos={};let bx=0,by=0,bw=0;const weights=[];
 for(const sp of SCENE_SPEAKERS){
  const isActive=active.has(sp.id);
  const a=sp.angle*Math.PI/180,dist=sp.lfe?R*.55:R;
  const x=sp.lfe?cx-R*.62:cx+Math.sin(a)*dist,y=sp.lfe?cy+R*.5:cy-Math.cos(a)*dist;
  pos[sp.id]=[x,y];
  if(isActive){
   ctx.strokeStyle='#57d6b1';ctx.globalAlpha=.75;ctx.lineWidth=sceneCoeffWidth(sp.id);ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(x,y);ctx.stroke();ctx.globalAlpha=1;
   const ang=Math.atan2(y-cy,x-cx);ctx.fillStyle='#57d6b1';ctx.beginPath();
   ctx.moveTo(x,y);ctx.lineTo(x-9*Math.cos(ang-.45),y-9*Math.sin(ang-.45));ctx.lineTo(x-9*Math.cos(ang+.45),y-9*Math.sin(ang+.45));ctx.closePath();ctx.fill();
  }
  const db=sp.peak===null?undefined:outPair[sp.peak];const n=Number(db),has=Number.isFinite(n);
  const r=has?6+((Math.max(-60,Math.min(0,n))+60)/60)*16:4;
  ctx.globalAlpha=isActive?1:.28;
  ctx.fillStyle=isActive?(has?'#f6a96b':'#1a2a40'):'#1a2a40';ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
  ctx.strokeStyle='#91a4bf';ctx.stroke();
  ctx.fillStyle='#7890ad';ctx.font='bold 12px sans-serif';ctx.textAlign='center';
  ctx.fillText(sp.label,x,y-r-8);
  ctx.font='10px sans-serif';ctx.fillText(has?vuDbText(n):'N/D',x,y+r+16);
  ctx.globalAlpha=1;
  if(has&&isActive&&!sp.lfe){const wt=Math.pow(10,n/10);weights.push([sp.id,wt]);bx+=x*wt;by+=y*wt;bw+=wt;}
 }
 ctx.fillStyle='#57d6b1';ctx.beginPath();ctx.arc(cx,cy,5,0,Math.PI*2);ctx.fill();
 ctx.fillStyle='#7890ad';ctx.font='10px sans-serif';ctx.fillText('LISTENER',cx,cy+20);
 if(bw>0){bx/=bw;by/=bw;ctx.strokeStyle='#57d6b1';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(bx-9,by);ctx.lineTo(bx+9,by);ctx.moveTo(bx,by-9);ctx.lineTo(bx,by+9);ctx.stroke();
  const tot=bw;set('scene-baricentro',weights.map(([id,wt])=>`${id.toUpperCase()} ${Math.round(wt/tot*100)}%`).join(' · '));}
 else set('scene-baricentro','N/D');
 ctx.textAlign='left';
 syncSceneTargetLabel();
 try{const plan=window.ChronauraChannelMapper?.matrixPlan();if(plan)set('scene-plan',scenePlanText(plan));}catch{}
}
// TST-100: VU ballistics are presentation-only. Targets still come from the
// existing Engine peak metrics, but AudioLab polls them every 500 ms while
// visible and a rAF loop applies exponential smoothing locally, so needles
// glide instead of jumping on each coarse peak sample.
// TST-106: the Engine peak fields are window peaks (IN consumed by each
// /status read via exchange(0), OUT reset every 250 ms publish), so a raw
// instant-attack/linear-fall needle sawtooths at 2 Hz.
// TST-112: the first-order exponential follower still had velocity corners at
// every 500 ms target step (audibly "robotic" fall-off). Replaced with a
// second-order inertial ballistic (position + velocity spring-damper driven
// by the real frame dt, sub-stepped on long frames): velocity is continuous,
// attack has a slight analog overshoot, release glides with a long tail.
// Presentation-only, no extra polling; numeric peak readouts unchanged.
const VU_ATTACK_TAU_S=0.04,VU_RELEASE_TAU_S=0.3;
const VU_SPRING_ATTACK_HZ=22,VU_SPRING_RELEASE_HZ=2.6,VU_SPRING_ZETA_ATTACK=0.55,VU_SPRING_ZETA_RELEASE=0.9;
let vuTargets=null,vuShown=null,vuVel=null,vuRafId=null,vuLastTs=0,vuPollInFlight=false;
function vuFinitePair(pair){const a=Array.isArray(pair)?pair:[];return [Number.isFinite(Number(a[0]))?Number(a[0]):null,Number.isFinite(Number(a[1]))?Number(a[1]):null];}
function vuMcChannelNames(){
 // GUI-05/U10: logical output channel names come from the Channel Mapper
 // model (outputChannelNames: forced 2.0 destination, else layout names);
 // no name/device is invented here and an absent mapper yields no grid.
 try{const n=window.ChronauraChannelMapper?.outputChannelNames?.();
   return Array.isArray(n)&&n.length?n.map(String):null;}catch{return null;}
}
function vuMcFinite(arr){const a=Array.isArray(arr)?arr:[];return a.map(v=>Number.isFinite(Number(v))?Number(v):null);}
function renderMcVuMeters(peakIn,peakOut){
 const host=$('vu-mc-meters');if(!host)return;
 const names=vuMcChannelNames()||[];
 const key=names.join(',');
 if(host.dataset.key!==key){
  host.dataset.key=key;host.replaceChildren();
  for(const name of names){
   const wrap=document.createElement('div');wrap.className='vu-meter';
   const cv=document.createElement('canvas');cv.id='vu-mc-'+name;cv.width=360;cv.height=220;
   cv.setAttribute('role','img');
   cv.setAttribute('aria-label',`Vumeter canale ${name}: lancetta verde picco ingresso, lancetta arancione picco uscita`);
   const read=document.createElement('div');read.className='vu-readout scope-overlay-legend';
   read.setAttribute('aria-label',`Picchi canale ${name}`);
   for(const [kind,label] of [['in','INPUT'],['out','OUTPUT']]){
    const s=document.createElement('span');s.className='scope-series';
    const sw=document.createElement('i');sw.className='scope-swatch '+(kind==='in'?'input':'output');
    const b=document.createElement('b');b.textContent=label;
    const sm=document.createElement('small');sm.id=`vu-mc-${name}-${kind}`;sm.textContent='N/D';
    s.append(sw,b,sm);read.append(s);
   }
   wrap.append(cv,read);host.append(wrap);
  }
 }
 const inn=vuMcFinite(peakIn),out=vuMcFinite(peakOut);
 for(let i=0;i<names.length;i++){
  set(`vu-mc-${names[i]}-in`,vuDbText(inn[i]));set(`vu-mc-${names[i]}-out`,vuDbText(out[i]));
 }
}
function renderVuMeters(peakIn,peakOut){
 lastVuPeakIn=peakIn;lastVuPeakOut=peakOut;
 renderSceneMap(peakIn,peakOut);
 if(!vuEnabled)return;
 vuTargets={inn:vuFinitePair(peakIn),out:vuFinitePair(peakOut)};
 if(!vuShown){vuShown={inn:[...vuTargets.inn],out:[...vuTargets.out]};vuVel={inn:[0,0],out:[0,0]};}
 // U10: size the needle spring arrays to the MC logical channels too, so
 // channels beyond the stereo pair keep their own (null -> rest) state.
 const mcN=(vuMcChannelNames()||[]).length;
 if(mcN>2){
  for(const kind of ['inn','out']){while(vuTargets[kind].length<mcN)vuTargets[kind].push(undefined);
   while(vuShown[kind].length<mcN)vuShown[kind].push(undefined);while(vuVel[kind].length<mcN)vuVel[kind].push(0);}
 }
 const inPair=Array.isArray(peakIn)?peakIn:[],outPair=Array.isArray(peakOut)?peakOut:[];
 set('vu-left-in',vuDbText(inPair[0]));set('vu-left-out',vuDbText(outPair[0]));
 set('vu-right-in',vuDbText(inPair[1]));set('vu-right-out',vuDbText(outPair[1]));
 renderMcVuMeters(peakIn,peakOut);
 if(!vuRafId){vuLastTs=0;vuRafId=requestAnimationFrame(vuFrame);}
}
function vuStep(state,target,dt){
 // state = {x, v} (level dB, velocity dB/s). Semi-implicit Euler on a damped
 // spring toward the target; attack stiffer/quicker than release. Semi-implicit
 // integration is unconditionally stable for these constants at frame rates.
 if(target===null||target===undefined||!Number.isFinite(Number(target)))return state;
 const t=Number(target);
 if(!Number.isFinite(Number(state.x))){state.x=t;state.v=0;return state;}
 const steps=Math.max(1,Math.min(8,Math.ceil(Math.max(0,dt)/0.02)));
 const h=Math.max(0,dt)/steps;
 for(let s=0;s<steps;s++){
  const rising=t>=state.x;
  const omega=2*Math.PI*(rising?VU_SPRING_ATTACK_HZ:VU_SPRING_RELEASE_HZ);
  const zeta=rising?VU_SPRING_ZETA_ATTACK:VU_SPRING_ZETA_RELEASE;
  const accel=omega*omega*(t-state.x)-2*zeta*omega*state.v;
  state.v+=accel*h;state.x+=state.v*h;
 }
 if(Math.abs(t-state.x)<0.05&&Math.abs(state.v)<0.5){state.x=t;state.v=0;}
 return state;
}
function vuFrame(ts){
 vuRafId=null;
 if(!vuEnabled||!vuTargets||!vuShown||!vuVel)return;
 const dt=vuLastTs?(ts-vuLastTs)/1000:0;vuLastTs=ts;
 let moving=false;
 const chCount=Math.max(vuTargets.inn.length,vuTargets.out.length,vuShown.inn.length,vuShown.out.length);
 for(let ch=0;ch<chCount;ch++){
  for(const kind of ['inn','out']){
   const st=vuStep({x:vuShown[kind][ch],v:vuVel[kind][ch]},vuTargets[kind][ch],dt);
   if(st.x!==vuShown[kind][ch]||st.v!==vuVel[kind][ch]){vuShown[kind][ch]=st.x;vuVel[kind][ch]=st.v;moving=true;}
  }
 }
 drawVuMeter('vu-left','L',vuShown.inn[0],vuShown.out[0]);
 drawVuMeter('vu-right','R',vuShown.inn[1],vuShown.out[1]);
 // GUI-05/U10: in multichannel each logical channel gets its own IN/OUT
 // meter; needles follow the same spring targets per index (channels beyond
 // the exposed peaks stay at rest / N/D, never copied from another channel).
 const mcNames=vuMcChannelNames()||[];
 for(let i=0;i<mcNames.length;i++)drawVuMeter('vu-mc-'+mcNames[i],mcNames[i],vuShown.inn[i],vuShown.out[i]);
 if(moving||vuTargets.inn.some(v=>v!==null)||vuTargets.out.some(v=>v!==null))vuRafId=requestAnimationFrame(vuFrame);
}
async function refreshVuPeaks(){
 const panel=$('page-lab');
 if(!vuEnabled||!panel||!panel.classList.contains('show')||vuPollInFlight)return;
 vuPollInFlight=true;
 try{
  const st=await get('/status');
  const eng=st?.engine;
  if(eng&&st.connected){
   const cap=eng.capture?.measured?.peak_dbfs,play=eng.playback?.measured?.peak_dbfs;
   if(cap||play)renderVuMeters(cap,play);
  }
 }catch(e){/* VU polling is best-effort UI: numeric readouts stay on the 3 s refresh */}
 finally{vuPollInFlight=false;}
}
setInterval(refreshVuPeaks,500);
setVuEnabled(vuEnabled);
const SCOPE_CHANNEL_MAP={l:0,r:1};
let lastAnalyzerSnapshot=null;
function traceStartSec(trace){
 const rate=Number(trace.rateHz),first=Number(trace.firstFrame);
 return Number.isFinite(rate)&&rate>0&&Number.isFinite(first)?first/rate:null;
}
function drawSignalOverlay(canvasId,inputData,inputFormat,outputData,outputFormat,outputNote='',tracesMeta=null){
 const canvas=$(canvasId);if(!canvas)return;const ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
 ctx.clearRect(0,0,w,h);ctx.fillStyle='#070d17';ctx.fillRect(0,0,w,h);ctx.strokeStyle='#1a2a40';ctx.lineWidth=1;
 for(let k=1;k<4;k++){const y=h*k/4;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
 const valid=data=>Array.isArray(data)&&data.length>=4;
 const hasInput=valid(inputData),hasOutput=valid(outputData);
 const selected=$('scope-channel')?.value||'l';
 const stereoIndex=SCOPE_CHANNEL_MAP[selected]??0;
 ctx.fillStyle='#7890ad';ctx.font='10px sans-serif';ctx.fillText(selected.toUpperCase(),8,h*.12);
 if(!hasInput&&!hasOutput){ctx.font='14px sans-serif';ctx.fillText(outputNote||'In attesa di campioni PCM',18,32);return;}
 // TST-100: shared real-time axis. Each trace is placed by its own engine
 // instant (first_engine_frame / rate_hz), so different rates/burst lengths
 // stay aligned instead of being stretched onto the same canvas width.
 // The FIR group delay (filter_delay_ms, snapshot top-level) is added to the
 // input trace position; FIFO/prebuffer and DAC queue are NOT in this
 // snapshot and are declared in the note, never hidden.
 const delaySec=(Number(tracesMeta?.filterDelayMs)||0)/1000;
 const traces=[
  {data:outputData,format:outputFormat,color:'#f6a96b',channel:stereoIndex,startSec:tracesMeta?.outputStartSec??null,label:'OUT'},
  {data:inputData,format:inputFormat,color:'#57d6b1',channel:stereoIndex,startSec:tracesMeta?.inputStartSec??null,label:'IN'}
 ];
 const timed=traces.filter(t=>valid(t.data)&&Number.isFinite(t.startSec));
 let t0=0,t1=1;
 if(timed.length){
  const ends=timed.map(t=>t.startSec+Math.floor(t.data.length/2)/Math.max(1,Number(tracesMeta?.[t.label==='IN'?'inputRateHz':'outputRateHz'])||1));
  t0=Math.min(...timed.map(t=>t.startSec));t1=Math.max(...ends,(t0+0.001));
  if(t1-t0<1e-6)t1=t0+1e-6;
 }
 // TST-106: operator zoom. The full snapshot span (often only a few ms) is
 // too wide to judge IN vs OUT deviation; a narrower window centered on the
 // overlap of the two traces magnifies the comparison region. 'full' = span.
 const zoomMs=Number($('scope-zoom')?.value)||0;
 if(timed.length>=2&&zoomMs>0){
  const win=zoomMs/1000;
  if(win<(t1-t0)){
   const c0=Math.max(t0,...timed.map(t=>t.label==='IN'?t.startSec+delaySec:t.startSec));
   const c1=Math.min(t1,...timed.map(t=>t.startSec+Math.floor(t.data.length/2)/Math.max(1,Number(tracesMeta?.[t.label==='IN'?'inputRateHz':'outputRateHz'])||1)));
   const center=(c0<c1?(c0+c1)/2:(t0+t1)/2);
   t0=Math.max(t0,center-win/2);t1=Math.min(t1,t0+win);t0=Math.max(Math.min(...timed.map(t=>t.startSec)),t1-win);
  }
 }
 for(const trace of traces){
  if(!valid(trace.data))continue;
  const frames=Math.floor(trace.data.length/2),scale=trace.format==='S16_LE'?32768:2147483648,base=h*.5,amp=h*.34;
  const rate=Number(trace.label==='IN'?tracesMeta?.inputRateHz:tracesMeta?.outputRateHz)||44100;
  const startSec=trace.label==='IN'&&Number.isFinite(trace.startSec)?trace.startSec+delaySec:(trace.startSec??0);
  ctx.strokeStyle=trace.color;ctx.lineWidth=1.6;ctx.setLineDash(trace.color==='#57d6b1'?[5,4]:[]);ctx.beginPath();
  let started=false;
  for(let i=0;i<frames;i++){
   const t=startSec+i/rate;
   const x=timed.length?((t-t0)/(t1-t0))*(w-1):i*Math.max(1,w-1)/Math.max(1,frames-1);
   if(x<-20||x>w+20)continue;
   const sample=Number(trace.data[i*2+trace.channel])||0;
   const y=Math.max(2,Math.min(h-2,base-(sample/scale)*amp));
   if(!started){ctx.moveTo(x,y);started=true;}else ctx.lineTo(x,y);
  }
  ctx.stroke();
 }
 ctx.setLineDash([]);
 ctx.fillStyle='#7890ad';ctx.font='11px sans-serif';
 if(!hasInput)ctx.fillText('INPUT non disponibile',28,16);
 if(!hasOutput)ctx.fillText(outputNote||'OUTPUT non disponibile',28,30);
 else if(timed.length>=2)ctx.fillText(`Asse tempo reale ${((t1-t0)*1000).toFixed(1)} ms · allineato per first_engine_frame/rate${delaySec?` · +ritardo FIR ${(delaySec*1000).toFixed(3)} ms`:' · senza ritardo FIR dichiarato'} · FIFO/DAC non compensati`,28,h-10);
}
function scopeTracesMeta(snapshot,ins,outs){
 const mod=outs?.modulator_input||null;
 const modSamples=Array.isArray(mod?.samples_interleaved)&&mod.samples_interleaved.length>=4?mod.samples_interleaved:null;
 const isDop=outs?.format==='DoP256';
 return {
  filterDelayMs:Number(snapshot?.filter_delay_ms)||0,
  inputRateHz:Number(ins?.rate_hz)||0,
  outputRateHz:Number(isDop?(mod?.rate_hz||outs?.rate_hz):outs?.rate_hz)||0,
  inputStartSec:traceStartSec({rateHz:ins?.rate_hz,firstFrame:ins?.first_engine_frame}),
  outputStartSec:isDop?traceStartSec({rateHz:mod?.rate_hz,firstFrame:mod?.first_engine_frame}):traceStartSec({rateHz:outs?.rate_hz,firstFrame:outs?.first_engine_frame}),
  outputData:isDop?modSamples:outs?.samples_interleaved,
  outputFormat:isDop?(mod?.format||'S32_LE'):outs?.format
 };
}
function redrawAnalyzerFromCache(){const s=lastAnalyzerSnapshot;if(!s){drawSignalOverlay('scope-overlay',null,'S16_LE',null,'S32_LE');return;}const{ins,outs}=s;const meta=scopeTracesMeta(s.snapshot||{},ins,outs);if(outs.format==='DoP256'){const note=outs.note||'DoP256: trasporto non-PCM; traccia arancione = PCM pre-modulatore.';drawSignalOverlay('scope-overlay',ins.samples_interleaved,ins.format,meta.outputData,meta.outputFormat,meta.outputData?note:'',meta);}else drawSignalOverlay('scope-overlay',ins.samples_interleaved,ins.format,meta.outputData,meta.outputFormat,'',meta);}
async function refreshAnalyzer(){
 const panel=$('page-lab');if(!panel||!panel.classList.contains('show'))return;
 // GUI-05/U10: the Signal Path Analyzer is stereo-only (L/R tap); in
 // multichannel its card is hidden and polling/drawing stops entirely.
 if(document.body?.dataset?.processingMode==='multichannel')return;
 if(window.ChronauraLazyUI&&!ChronauraLazyUI.analyzerVisible())return;
 try{const a=await get('/analyzer');const mode=a.mode||'off';set('analyzer-state',mode.toUpperCase());
  const enabled=mode==='scope';$('analyzer-enable').disabled=enabled;$('analyzer-disable').disabled=!enabled;
  if(!enabled){set('analyzer-note','Tap disattivato: nessuna copia di campioni per l’analisi.');set('scope-input-meta','N/D');set('scope-output-meta','N/D');set('scope-output-note','');set('scope-sequence','Snapshot: N/D');set('scope-drops','Snapshot persi: N/D');set('scope-residual','Residual: non disponibile');drawSignalOverlay('scope-overlay',null,'S16_LE',null,'S32_LE');return;}
  if(!a.snapshot){set('analyzer-note','SCOPE attivo · in attesa del primo blocco audio valido.');set('scope-input-meta','N/D');set('scope-output-meta','N/D');set('scope-output-note','');set('scope-sequence','Snapshot: N/D');set('scope-drops','Snapshot persi: N/D');set('scope-residual','Residual: non disponibile');drawSignalOverlay('scope-overlay',null,'S16_LE',null,'S32_LE');return;}
  const s=a.snapshot,ins=s.input||{},outs=s.output||{};lastAnalyzerSnapshot={ins,outs,snapshot:s};set('analyzer-note','Tap attivi · snapshot periodici · worker nel Control Plane su CPU 0.');
  set('scope-input-meta',`${ins.rate_hz} Hz · ${ins.format} · ${ins.frames} frame`);
  set('scope-output-meta',`${outs.rate_hz} Hz · ${outs.format} · ${outs.frames||0} frame`);
  const meta=scopeTracesMeta(s,ins,outs),mod=outs.modulator_input||null;
  if(outs.format==='DoP256'){
   const note=outs.note||'DoP256: trasporto non-PCM; traccia arancione = PCM pre-modulatore.';
   drawSignalOverlay('scope-overlay',ins.samples_interleaved,ins.format,meta.outputData,meta.outputFormat,meta.outputData?'':note,meta);
   set('scope-output-note',meta.outputData?`${note} · pre-modulatore ${mod.rate_hz} Hz · ${mod.frames||0} frame (copiati ${meta.outputData.length/2}) · ritardo FIR ${meta.filterDelayMs} ms · allineamento per first_engine_frame/rate, FIFO/DAC non compensati.`:note+' PCM pre-modulatore non ancora pubblicato da questo Engine (serve rebuild).');
  }
  else{drawSignalOverlay('scope-overlay',ins.samples_interleaved,ins.format,meta.outputData,meta.outputFormat,'',meta);set('scope-output-note',outs.note||(!Array.isArray(meta.outputData)||meta.outputData.length<4?'Campioni PCM output non disponibili.':''));}
  set('scope-sequence',`Snapshot: ${s.sequence} · input frame ${ins.first_engine_frame}`);set('scope-drops',`Snapshot persi: ${s.dropped_snapshots}`);set('scope-residual',s.residual?.available?'Residual: disponibile':'Residual: non calcolato · allineamento non ancora implementato');
 }catch(e){set('analyzer-note',`Analyzer non disponibile: ${e.message}`);set('scope-input-meta','N/D');set('scope-output-meta','N/D');set('scope-output-note','');set('scope-sequence','Snapshot: N/D');set('scope-drops','Snapshot persi: N/D');set('scope-residual','Residual: non disponibile');drawSignalOverlay('scope-overlay',null,'S16_LE',null,'S32_LE');}
}
async function setAnalyzerMode(mode){if(simulationInfo.enabled){set('analyzer-message','Analyzer live non disponibile nel Sandbox virtuale.');return;}const note=$('analyzer-note');note.textContent='Invio comando al motore…';try{const r=await fetch(API+'/analyzer/mode',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode})});const data=await r.json();if(!r.ok)throw new Error(data.error||`HTTP ${r.status}`);note.textContent=data.applied||'Comando inviato';await refreshAnalyzer();}catch(e){note.textContent=`Errore Analyzer: ${e.message}`;}}

function itemRow(title,detail,tag,actions=[]){const row=document.createElement('div');row.className='profile';const left=document.createElement('div');const b=document.createElement('b');b.textContent=title||'Componente';const sm=document.createElement('small');sm.textContent=detail||'';left.append(b,sm);const right=document.createElement('div');right.style.display='flex';right.style.gap='6px';right.style.alignItems='center';if(tag){const t=document.createElement('span');t.className='tag '+(tag==='RUNTIME'?'ok':'neutral');t.textContent=tag;right.append(t);}for(const a of actions){const btn=document.createElement('button');btn.type='button';btn.className='btn';btn.textContent=a.label;btn.addEventListener('click',a.run);right.append(btn);}row.append(left,right);return row;}
async function refreshComponents(){try{const c=await get('/components');cache.components=c;const ht=c.hardware_target||{};set('developer-target-state',ht.configured?`${ht.label||'Target'} · ${String(ht.fingerprint||'').slice(0,16)}…`:'Non configurato · acquisire il target locale');if(c.developer_mode?.available===false){const note=$('developer-message');if(note&&!note.textContent)note.textContent='Developer Mode non configurato sul servizio Studio.';}if(cache.profiles){renderProfiles(cache.profiles);renderFilters(cache.profiles.filters);if(cache.config)renderConfig(cache.config);}const av=$('components-available'),im=$('components-imported');if(!av||!im)return;const nodes=[];for(const [kind,label] of [['filters','FIR / CAF'],['eq','EQ / CAEQ'],['modulators','Modulatori / specifiche']]){const list=c.available?.[kind]||[];for(const x of list){const cid=x.candidate_id||x.id||'';const title=x.display_name||x.name||x.label||cid;const info=kind==='filters'?`${x.oversampling||'?'}× · ${x.total_taps||'?'} tap · ${x.validation_state||'candidato'} · ${x.target_status||'target non verificato'}`:kind==='eq'?`${(x.bands||[]).length} bande · ${x.target_status||'target non verificato'} · offline` :`${x.topology||'Specifiche NTF'} · ${x.target_status||'solo ricerca'}`;nodes.push(itemRow(`${label}: ${title}`,`${cid} · ${info}`,x.runtime_eligible?'RUNTIME':'LAB',[{label:'Importa',run:async()=>{try{const r=await post('/components/import',{kind:kind==='filters'?'filter':kind==='eq'?'eq':'modulator',candidate_id:cid});$('components-message').textContent=r.runtime_eligible?'Componente qualificato e importato. Puoi selezionarlo in staged.':'Importato in QUARANTENA: serve qualifica hardware locale prima dell’attivazione.';await refreshComponents();await refresh();}catch(e){$('components-message').textContent=`Importazione rifiutata: ${e.message}`;}}}]));}}
 av.replaceChildren(...(nodes.length?nodes:[Object.assign(document.createElement('div'),{className:'mutedline',textContent:'Nessun candidato nel workspace Lab. Generare prima un artefatto nel Virtual DAC Lab.'})]));
 const importedRows=[];for(const [kind,label,arr] of [['filters','FIR / CAF',c.imported?.filters||[]],['eq','EQ / CAEQ',c.imported?.eq||[]],['modulator','Modulator spec',c.imported?.modulators||[]]])for(const x of arr){const detail=`${x.id} · ${x.validation||'importato'} · ${x.qualification_state||'qualifica non eseguita'} · SHA-256 ${String(x.sha256||'').slice(0,16)}…`;const actions=x.runtime_eligible?[{label:'Seleziona',run:async()=>{try{const r=await post('/components/select',{kind,id:x.id});$('components-message').textContent=`${r.selected.display_name} selezionato in configurazione staged (${r.config_key}). Ferma l’engine e applica la configurazione.`;await refresh();}catch(e){$('components-message').textContent=`Selezione non riuscita: ${e.message}`;}}}]:[];importedRows.push(itemRow(`${label}: ${x.display_name||x.id}`,detail,x.runtime_eligible?'RUNTIME':'QUARANTENA',actions));}
 im.replaceChildren(...(importedRows.length?importedRows:[Object.assign(document.createElement('div'),{className:'mutedline',textContent:'Nessun componente importato.'})]));
 }catch(e){const el=$('components-message');if(el)el.textContent=`Component Manager non disponibile: ${e.message}`;}}
function renderAdvisor(a,s){
 cache.advisor=a;cache.safety=s;set('advisor-overall',a.overall||'N/D');
 const evaluation=a.evaluation||s.evaluation,evaluationElement=$('advisor-config-evaluation');
 const configSourceLabels={simulation:'Sandbox virtuale',staged:'configurazione staged',applied:'configurazione applicata',configured:'configurazione installata',unavailable:'configurazione non disponibile'};
 const configStateLabels={simulated:'SIMULATA','staged-not-applied':'STAGED · NON APPLICATA',applied:'APPLICATA AL FILE CONFIG',configured:'CONFIGURAZIONE INSTALLATA',unavailable:'NON DISPONIBILE'};
 if(evaluationElement){
  if(!evaluation||!evaluation.configuration_state)evaluationElement.textContent='Origine configurazione non dichiarata dall’API; valutazione non attribuibile con certezza.';
  else{
   const source=configSourceLabels[evaluation.configuration_source]||'origine non riconosciuta';
   const state=configStateLabels[evaluation.configuration_state]||'stato non riconosciuto';
   const saved=evaluation.saved_at?` · salvata ${evaluation.saved_at}`:'';
   evaluationElement.textContent=`Preflight su ${source} · ${state}${saved}. ${evaluation.note||'Dettaglio della valutazione non disponibile.'}`;
  }
 }
 set('safety-state',simulationInfo.enabled?'SIMULAZIONE':s.state||'N/D');
 set('safety-can-start',simulationInfo.enabled?'Avvio Engine bloccato nel Sandbox':s.can_start?'Avvio consentito dal preflight':'Avvio bloccato dal preflight');
 set('advisor-cpu',a.host?.model||'N/D');
 const isa=Object.entries(a.host?.isa||{}).filter(([,v])=>v).map(([k])=>k.toUpperCase());
 set('advisor-isa',isa.join(' · ')||'Nessuna ISA rilevata');
 const avail=a.memory?.MemAvailable;set('advisor-memory',avail?`${(avail/1073741824).toFixed(2)} GB`:'N/D');
 const checks=(a.checks||[]).map(x=>itemRow(x.id,x.detail,String(x.state||'unknown').toUpperCase()));
 const dsdGeometry=a.dsd_fir_geometry||s.dsd_fir_geometry;
 if(dsdGeometry){
  const state=dsdGeometry.state==='compatible'?'PASS':dsdGeometry.state==='blocked'?'BLOCK': 'N/A';
  const detail=dsdGeometry.sample_rate_out_hz?`FIR ${dsdGeometry.filter||'selezionato'} → ${dsdGeometry.sample_rate_out_hz} Hz; ammessi 352800/705600 Hz.`:(dsdGeometry.reason||'Controllo non applicabile alla modalità selezionata.');
  checks.push(itemRow('DSD256 · geometria FIR',detail,state));
 }
 $('advisor-checks').replaceChildren(...(checks.length?checks:[Object.assign(document.createElement('div'),{className:'mutedline',textContent:'Nessuna verifica disponibile.'})]));
 const blockers=(s.blockers||[]).map(x=>itemRow('BLOCCO',x,'BLOCK'));
 $('safety-blockers').replaceChildren(...(blockers.length?blockers:[Object.assign(document.createElement('div'),{className:'mutedline',textContent:'Nessun blocco rilevato dal preflight.'})]));
 set('safety-warnings',(s.warnings||[]).join(' · ')||'Nessun avviso preflight.');
 set('safety-pill',simulationInfo.enabled?'ENGINE BLOCCATO · SANDBOX':String(s.state||'N/D').toUpperCase());
 const audio=a.audio||{},osText=String(cache.capabilities?.platform?.os?.value||''),win=/windows/i.test(osText);
 $('advisor-audio').textContent=win?[`WASAPI: ${audio.transports?.windows_audio?.status||'source-present-unqualified'}`,`WASAPI detail: ${audio.transports?.windows_audio?.note||audio.note||'Probe MMDevice non eseguito'}`,`ASIO: ${audio.transports?.windows_audio?.backends?.ASIO||'not_implemented'}`,`PCM stream aperto: NO (inventario read-only)`,`Qualifica endpoint/clock: NOT RUN`].join('\n\n'):[`/dev/snd: ${audio.dev_snd?'presente':'assente'}`,`ALSA cards: ${audio.proc_cards||'N/D'}`,`ALSA PCM: ${audio.proc_pcm||'N/D'}`,`aplay -l: ${audio.aplay?.stdout||audio.aplay?.error||'N/D'}`,`arecord -l: ${audio.arecord?.stdout||audio.arecord?.error||'N/D'}`,audio.note||'',`I2C control: ${audio.transports?.i2c_control?.status||'N/D'}${audio.transports?.i2c_control?.device_nodes?.length?' · '+audio.transports.i2c_control.device_nodes.join(', '):''}`,`I2S/ASoC: ${audio.transports?.i2s_audio?.status||'N/D'}`,`AES3/AES-EBU: ${audio.transports?.aes3_aes_ebu?.status||'N/D'}`,`Transport evidence: ${JSON.stringify(audio.transports||{},null,2)}`].join('\n\n');
 window.ChronauraHud?.syncSafety(s,simulationInfo.enabled===true);cache.safety=s;hudChecklist();
 const can=!!s.can_start&&!simulationInfo.enabled;
 $('engine-start-top').disabled=!can;
 for(const id of ['engine-stop-top','engine-apply'])if($(id))$(id).disabled=simulationInfo.enabled;
}
function renderCpuBenchmark(b){
 const result=b?.result||b||{};const running=!!b?.running||result.state==='running';
 const state=$('cpu-benchmark-state');if(state)state.textContent=running?'IN ESECUZIONE':String(result.state||'NON MISURATO').toUpperCase();
 set('cpu-bench-p99',Number.isFinite(Number(result.p99_block_ms))?`${Number(result.p99_block_ms).toFixed(3)} ms`:'N/D');
 set('cpu-bench-deadline',Number.isFinite(Number(result.deadline_ms))?`Deadline ${Number(result.deadline_ms).toFixed(3)} ms`:'Deadline N/D');
 const cyc=result.cpu_cycles_per_block_p99??result.tsc_ticks_per_block_p99;set('cpu-bench-cycles',Number.isFinite(Number(cyc))?Number(cyc).toLocaleString('it-IT'):'N/D');set('cpu-bench-counter',result.cycle_counter||'Contatore non disponibile');
 set('cpu-bench-simd',result.simd_path||'N/D');const isaRaw=result.detected_isa||{};const isaList=Array.isArray(isaRaw)?isaRaw:Object.entries(isaRaw).filter(([,v])=>!!v).map(([k])=>k.toUpperCase().replace('_','·'));set('cpu-bench-isa',isaList.join(' · ')||'ISA N/D');
 set('cpu-bench-duration',Number.isFinite(Number(result.duration_s))?`${Number(result.duration_s).toFixed(1)} s`:'N/D');set('cpu-bench-runs',result.runs?`${result.runs} blocchi misurati`:'N/D');
 const detail=$('cpu-benchmark-detail');if(detail)detail.textContent=running?'Benchmark in esecuzione a priorità SCHED_IDLE/nice 19. La riproduzione realtime mantiene precedenza.':JSON.stringify(result,null,2);
 const btn=$('cpu-benchmark-run');if(btn)btn.disabled=running;
 set('cpu-benchmark-message',b?.message||result.warning||'');
}
async function refreshCpuBenchmark(){try{const b=await get('/benchmark');renderCpuBenchmark(b);if(b?.state==='complete')await refreshAdvisor();}catch(e){set('cpu-benchmark-message',`Benchmark non disponibile: ${e.message}`);}}
async function startCpuBenchmark(){const btn=$('cpu-benchmark-run');if(btn)btn.disabled=true;set('cpu-benchmark-message','Avvio benchmark diagnostico…');try{const r=await post('/benchmark/run',{});renderCpuBenchmark(r);setTimeout(refreshCpuBenchmark,500);setTimeout(refreshCpuBenchmark,1800);setTimeout(refreshCpuBenchmark,4500);setTimeout(refreshCpuBenchmark,9000);setTimeout(refreshCpuBenchmark,18000);}catch(e){set('cpu-benchmark-message',`Avvio rifiutato: ${e.message}`);if(btn)btn.disabled=false;}}
async function refreshAdvisor(){try{const [a,s]=await Promise.all([get('/advisor'),get('/safety')]);renderAdvisor(a,s);}catch(e){set('advisor-overall',`Errore: ${e.message}`);}}
async function engineAction(action){if(simulationInfo.enabled){const blocked=$('staged-msg')||$('components-message');if(blocked)blocked.textContent='Operazione bloccata: Sandbox virtuale attivo. Nessun comando viene inviato all’Engine.';return;}const msg=$('staged-msg')||$('components-message');if(msg)msg.textContent=`Operazione ${action}…`;try{const r=await post(`/engine/${action}`,{});if(msg)msg.textContent=`${action}: ${r.stdout||'comando completato'}`;await refresh();await refreshAdvisor();}catch(e){if(msg)msg.textContent=`${action} rifiutato: ${e.message}`;await refreshAdvisor();}}
let isApplyingConfig=false;
const APPLY_BUTTON_IDS=['save-capture-device','save-playback-device','save-capture-device-staged','save-playback-device-staged','rack-apply','rack-stage','engine-apply','dsp-save-staged-only'];
function setConfigApplying(applying){isApplyingConfig=applying;for(const id of APPLY_BUTTON_IDS){const b=$(id);if(b)b.disabled=applying;}const submit=document.querySelector('#dsp-form [type="submit"]');if(submit)submit.disabled=applying;}
function setApplyMessages(ids,text){for(const id of ids||[]){const e=$(id);if(e)e.textContent=text;}}
// TST-111: poll /status until the Engine reports connected (service started
// is not the same as Engine connected); returns status or null on timeout.
async function pollEngineConnected(attempts=15,delayMs=1000){
 for(let i=0;i<attempts;i++){
  try{const s=await get('/status');cache.status=s;if(s?.connected)return s;}
  catch(e){/* transient: keep polling until timeout */}
  if(i<attempts-1)await new Promise(r=>setTimeout(r,delayMs));
 }
 return cache.status?.connected?cache.status:null;
}
// TST-111: start with ONE Safety-benchmark retry. The server rechecks Safety
// at /engine/start (config_apply.py): a benchmark still aligned to the OLD
// configuration returns 409 after STOP/apply already happened, which used to
// leave the Engine offline with only a generic message.
async function startEngineWithSafetyRetry(messages){
 try{
  return await post('/engine/start',{});
 }catch(firstErr){
  const blockers=Array.isArray(firstErr?.data?.safety?.blockers)?firstErr.data.safety.blockers:[];
  const safetyBlocked=firstErr?.status===409&&(blockers.length>0||String(firstErr.message||'').includes('Safety')||String(firstErr.message||'').includes('Blocchi'));
  if(!safetyBlocked)throw firstErr;
  const benchEligible=blockers.some(b=>String(b).includes('CPU non qualificata'))||String(firstErr.message||'').includes('CPU non qualificata');
  if(benchEligible){
   setApplyMessages(messages,'Avvio rifiutato dal Safety Interlock (benchmark non allineato alla nuova configurazione): lo rieseguo e riprovo una volta…');
   await startCpuBenchmark();
   for(let i=0;i<15;i++){await new Promise(r=>setTimeout(r,2000));await refreshAdvisor();if(cache.safety?.can_start!==false)break;}
  }
  if(cache.safety?.can_start===false)throw firstErr;
  setApplyMessages(messages,'Riavvio Engine (secondo tentativo dopo riallineamento Safety)…');
  return await post('/engine/start',{});
 }
}
async function applyConfigImmediately(payload,options={}){
 const messages=options.messages||['staged-msg'];
 if(isApplyingConfig){setApplyMessages(messages,'Applicazione già in corso…');return {ok:false,reason:'already-applying'};}
 if(simulationInfo.enabled){
  try{
   if(payload){setApplyMessages(messages,'Salvataggio virtuale nel Sandbox…');const r=await put('/config/staged',payload);if(r.staged){cache.config=cache.config||{};cache.config.staged=r.staged;}options.onStaged?.();}
   await refresh();
   setApplyMessages(messages,'Sandbox attivo: configurazione virtuale salvata in staged. Nessun Engine reale modificato.');
   return {ok:true,simulation:true};
  }catch(e){setApplyMessages(messages,`Salvataggio Sandbox rifiutato: ${e.message}`);return {ok:false,error:e};}
 }
 const wasConnected=!!cache.status?.connected;
 if(wasConnected&&options.stopIfRunning===false){setApplyMessages(messages,'Applicazione bloccata: ferma prima l’Engine, poi applica la configurazione staged.');return {ok:false,reason:'engine-running'};}
 setConfigApplying(true);
 try{
  if(payload){
   setApplyMessages(messages,'Validazione e salvataggio staged…');
   const stagedResult=await put('/config/staged',payload);
   if(stagedResult?.staged){cache.config=cache.config||{};cache.config.staged=stagedResult.staged;}
   options.onStaged?.();
  }
   const shouldStart=wasConnected||options.startIfStopped===true;
   // Preflight BEFORE touching the Engine (TST-096): Safety evaluates
   // configured+staged, so a blocked change must leave a running Engine
   // connected and untouched. Only Safety-approved changes stop/restart it.
   if(shouldStart){
    await refreshAdvisor();
    if(cache.safety?.can_start===false){
     const benchEligible=Array.isArray(cache.safety?.blockers)&&cache.safety.blockers.some(b=>String(b).includes('CPU non qualificata'));
     if(benchEligible){
      setApplyMessages(messages,'Avvio Engine bloccato: benchmark CPU non allineato alla nuova configurazione. Lo rieseguo automaticamente…');
      await startCpuBenchmark();
      for(let i=0;i<15;i++){await new Promise(r=>setTimeout(r,2000));await refreshAdvisor();if(cache.safety?.can_start!==false)break;}
     }
     if(cache.safety?.can_start===false){
      const blockers=Array.isArray(cache.safety?.blockers)?cache.safety.blockers:[];
      const detail=blockers.length?` Blocchi: ${blockers.join(' · ')}`:' Verifica Hardware Advisor prima di avviare.';
      await refresh();
      setApplyMessages(messages,`Applicazione annullata prima dell'arresto: il Safety Interlock blocca la nuova configurazione.${detail} Engine lasciato collegato e invariato: configurazione staged conservata, correggi la causa e riprova.`);
      return {ok:false,reason:'safety-blocked',blockers};
     }
    }
   }
  if(wasConnected){setApplyMessages(messages,'Arresto Engine…');await post('/engine/stop',{});}
  setApplyMessages(messages,'Applicazione configurazione…');
  const applied=await post('/config/apply',{});
  let started=null;
  if(shouldStart){
   setApplyMessages(messages,'Riavvio Engine…');started=await startEngineWithSafetyRetry(messages);
    // TST-111: systemd "started" does not prove the Engine connected. Poll
    // /status and report the precise cause instead of a blind success.
    const connectedStatus=await pollEngineConnected();
    if(!connectedStatus){
     await refresh();await refreshAdvisor();
     const srv=cache.status?.engine?.alsa_last_error;
     const hint=srv?.message?` Ultimo errore Engine: ${srv.where||''} ${srv.message}`:' Verifica journal Engine e Safety Interlock, poi riprova Avvia.';
     setApplyMessages(messages,`Configurazione applicata, ma l'Engine non risulta connesso entro il timeout.${hint} Non considerare attiva la nuova route finché /status non conferma connected=true.`);
     return {ok:false,reason:'engine-not-connected',applied,started};
    }
  }
  await refresh();await refreshAdvisor();
  setApplyMessages(messages,shouldStart?`Configurazione applicata e Engine connesso${started?.stdout?` · ${started.stdout}`:''}.`:`Configurazione applicata (${(applied.applied_keys||[]).join(', ')}). Engine fermo: avvia quando pronto.`);
  return {ok:true,applied,started};
 }catch(e){
  await refresh().catch(()=>{});
  setApplyMessages(messages,`Applicazione non riuscita: ${e.message}. Engine potrebbe essere fermo: correggi la causa indicata, poi riavvia l'Engine.`);
  return {ok:false,error:e};
 }finally{setConfigApplying(false);}
}
window.ChronauraApplyConfig={applyConfigImmediately,isApplying:()=>isApplyingConfig};
async function applyStaged(){await applyConfigImmediately(null,{messages:['engine-apply-msg'],stopIfRunning:false});}

// MC-GUI-01 autoscan feed (MC-DEC-01): the backend publishes the
// detected input geometry on the read-only listener endpoint; pushing it
// through the mapper's strict validator re-derives the Scene layout on a
// real geometry change. Polling failures keep the last valid state.
async function refreshInputStream(){
 try{const r=await get('/mc-listener');if(r?.inputStream)window.ChronauraChannelMapper?.setInputStream?.(r.inputStream);}catch(e){/* best-effort UI feed */}
}
async function refresh(){
 if(refreshInFlight){refreshRequested=true;return;}
 refreshInFlight=true;
 try{
   try{const health=await get('/health');if(health.ok!==true)throw new Error('Health check non valido');apiReachable=true;}
   catch(e){apiReachable=false;window.ChronauraHud?.syncApiReachable(false,e.message);stateDot(false,false);$('side-note').textContent=`Studio non raggiungibile · ${e.message} · verificare rete e servizio Studio`;console.warn('ChronAura Studio health:',e);hudChecklist();return;}
   window.ChronauraHud?.syncApiReachable(true);hudChecklist();
   const jobs=[get('/simulation'),get('/capabilities'),get('/profiles'),get('/status'),get('/telemetry'),get('/config'),get('/devices'),get('/patchbay'),get('/phase5')];
   const results=await Promise.allSettled(jobs);let failures=0;
   const value=i=>{if(results[i].status==='fulfilled')return results[i].value;failures++;console.warn('ChronAura Studio endpoint:',results[i].reason);return null;};
   const sim=value(0),caps=value(1),profile=value(2),status=value(3),telemetry=value(4),config=value(5),devices=value(6),patchbay=value(7),phase5=value(8);
   if(sim){renderSimulation(sim);if(sim.enabled)refreshSimEngine();else renderSimEngine(null);}
   if(config)cache.config=config;
    if(devices){renderDevices(devices);globalThis.ChronauraRack?.consumeInventory(devices);}
   else{
     const host=$('devices-list');
     set('devices-count','Scansione periferiche non riuscita');
     set('devices-note','Errore durante GET /api/v1/devices. I risultati precedenti non sono aggiornati: premi Aggiorna scansione e controlla il log API.');
     if(host){host.replaceChildren();const error=document.createElement('p');error.className='mutedline';error.textContent='Impossibile completare la scansione delle periferiche. Nessun dato precedente viene presentato come attuale.';host.append(error);}
   }
   if(profile){try{cache.profiles=profile;}catch(e){}renderProfiles(profile);renderFilters(profile.filters);if(config)renderConfig(config);}
   else if(!cache.profiles?.pipeline?.orders){try{const retry=await get('/profiles');if(retry?.pipeline){cache.profiles=retry;renderProfiles(retry);renderFilters(retry.filters);}}catch(e){console.warn('ChronAura Studio /profiles retry:',e);}}
   if(config)renderConfig(config);if(devices)renderDeviceSelectors();if(patchbay)renderPatchbay(patchbay);if(phase5)renderPhase5(phase5);
   if(caps)renderCapabilities(caps);if(status)renderEngine(status);else stateDot(true,!!cache.status?.connected);
   if(telemetry)renderTelemetry(telemetry);
   renderCpuSchedulerControls();
   refreshComponents();refreshAdvisor();
   window.ChronauraHud?.syncPartial(failures);hudChecklist();
   refreshInputStream();
   if(failures){$('side-note').textContent=`API raggiungibile · ${failures} endpoint non disponibili`; $('api-pill').textContent='● API ONLINE · DATI PARZIALI';$('api-pill').className='pill demo';}
   else if(!status){stateDot(true,false);}
 }finally{
   refreshInFlight=false;
   if(refreshRequested){refreshRequested=false;queueMicrotask(()=>refresh());}
 }
}
$('path-mode').addEventListener('change',()=>{setPathMode($('path-mode').value);markDspDirty();});
function markDspDirty(){dspFormDirty=true;const m=$('staged-msg');if(m)m.textContent='Modifiche locali non salvate. Il refresh automatico non le sovrascriverà.';renderOverview();globalThis.ChronauraPlayerHome?.syncPreset?.();}
$('output-mode').addEventListener('change',()=>{if(['direct','direct_dsd'].includes($('path-mode').value))$('output-mode').value=$('path-mode').value==='direct_dsd'?'dsd256':'pcm';updateDitherAvailability();});$('pcm-format').addEventListener('change',updateDitherAvailability);
function buildDspPayload(){
 const selectedMode=$('path-mode').value;
 const pathMode=['direct','direct_dsd','pcm_direct'].includes(selectedMode)?(selectedMode==='direct_dsd'?'direct':selectedMode):'fir';
 const outputMode=(selectedMode==='dsd'||selectedMode==='direct_dsd')?'dsd256':'pcm';
 const payload={path_mode:pathMode,output_mode:outputMode};
 if(pathMode==='fir'){const [bits,pcmContainerBits]=$('pcm-format').value.split(':').map(Number);Object.assign(payload,{gain_db:Number($('gain-input').value),filter:$('filter-select').value,dsd_modulator:$('mod-select').value,eq:$('eq-select').value,bits,pcm_container_bits:pcmContainerBits,dither_mode:$('dither-select').value,eq_auto_headroom:$('eq-auto-select').value==='true',drift:$('drift-select').value==='true'});}
 else if(pathMode==='direct'&&selectedMode==='direct_dsd')Object.assign(payload,{direct_eq:$('direct-eq').value,direct_asrc:$('direct-asrc').value==='true',direct_clock_monitor:$('direct-clock-monitor').value==='true',capture_rate:Number($('capture-rate').value),dsd_modulator:$('mod-select').value});
 else if(pathMode==='direct')Object.assign(payload,{direct_eq:$('direct-eq').value,direct_asrc:$('direct-asrc').value==='true',direct_clock_monitor:$('direct-clock-monitor').value==='true',capture_rate:Number($('capture-rate').value)});
 else if(pathMode==='pcm_direct')Object.assign(payload,{capture_rate:Number($('pcm-direct-rate').value),pcm_direct_bits:Number($('pcm-direct-bits').value)});
 // MC-GUI-01: additive staged 'mc' block from the Channel Mapper single
 // source of truth. Stereo (null) keeps the payload byte-identical;
 // MC apply/start then goes through the separate chronaura_mc_engine
 // branch (broker mc-start / MC unit), never the frozen stereo engine.
 const mcBlock=globalThis.ChronauraChannelMapper?.mcStagedBlock?.();
 if(mcBlock)payload.mc=mcBlock;
 return payload;
}
$('dsp-form').addEventListener('submit',async ev=>{
 ev.preventDefault();
 const payload=buildDspPayload();
 const result=await applyConfigImmediately(payload,{messages:['staged-msg'],onStaged:()=>{dspFormDirty=false;}});
 if(result.ok&&!simulationInfo.enabled)dspFormDirty=false;
});
$('dsp-save-staged-only')?.addEventListener('click',async()=>{
 const msg=$('staged-msg');msg.textContent='Salvataggio staged…';
 try{const data=await put('/config/staged',buildDspPayload());if(data.staged){cache.config=cache.config||{};cache.config.staged=data.staged;}msg.textContent='Configurazione salvata in staged · non applicata al motore.';dspFormDirty=false;await refresh();}
 catch(e){msg.textContent=`Errore: ${e.message}`;}
});
$('refresh-config').addEventListener('click',()=>{dspFormDirty=false;refresh();});
$('dsp-form').querySelectorAll('input,select').forEach(el=>{if(el.id!=='path-mode')el.addEventListener('input',markDspDirty);el.addEventListener('change',markDspDirty);});
$('capture-endpoint-select')?.addEventListener('change',()=>{captureDeviceDirty=true;if(globalThis.ChronauraEndpoints)globalThis.ChronauraEndpoints.setSelection('capture',$('capture-endpoint-select').value);set('capture-device-state','Selezione modificata · non salvata');});
$('capture-endpoint-select')?.addEventListener('blur',()=>setTimeout(renderDeviceSelectors,80));
$('playback-endpoint-select')?.addEventListener('change',()=>{playbackDeviceDirty=true;if(globalThis.ChronauraEndpoints)globalThis.ChronauraEndpoints.setSelection('playback',$('playback-endpoint-select').value);set('playback-device-state','Selezione modificata · non salvata');});
$('playback-endpoint-select')?.addEventListener('blur',()=>setTimeout(renderDeviceSelectors,80));
globalThis.ChronauraEndpoints?.subscribe(()=>renderDeviceSelectors());
$('save-capture-device')?.addEventListener('click',()=>saveDeviceSelection('capture'));
$('save-playback-device')?.addEventListener('click',()=>saveDeviceSelection('playback'));
$('save-capture-device-staged')?.addEventListener('click',()=>saveDeviceSelectionStagedOnly('capture'));
$('save-playback-device-staged')?.addEventListener('click',()=>saveDeviceSelectionStagedOnly('playback'));
async function sendLiveControl(cmd,value){if(simulationInfo.enabled){set('live-msg','Comando live disabilitato nel Sandbox: nessun controllo viene inviato al motore reale.');return false;}const msg=$('live-msg');msg.textContent=`Invio ${cmd}…`;delete msg.dataset.state;try{const r=await fetch(API+'/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd,value})});const data=await r.json();if(!r.ok)throw new Error(data.error||`HTTP ${r.status}`);pendingLiveControl={sequence:Number(data.sequence),cmd};msg.textContent=`Comando ${cmd} accodato · seq ${data.sequence}; attendo ACK motore.`;[200,450,800,1300,2000].forEach(ms=>setTimeout(refresh,ms));return true;}catch(e){pendingLiveControl=null;msg.textContent=`Comando rifiutato: ${e.message}`;msg.dataset.state='failed';return false;}}
$('apply-live-eq').addEventListener('click',()=>sendLiveControl('eq',$('live-eq').value));
$('apply-live-filter').addEventListener('click',()=>sendLiveControl('filter',$('live-filter').value));
$('apply-live-gain').addEventListener('click',()=>sendLiveControl('gain_db',$('live-gain').value));
$('apply-live-dither').addEventListener('click',()=>sendLiveControl('dither',$('live-dither').value));
$('apply-live-eq-auto').addEventListener('click',()=>sendLiveControl('eq_auto',$('live-eq-auto').value));

$('component-upload-button')?.addEventListener('click',async()=>{const file=$('component-upload-file')?.files?.[0],kind=$('component-upload-kind')?.value,msg=$('component-upload-message');if(!file){msg.textContent='Selezionare un pacchetto ZIP.';return;}if(file.size>5000000){msg.textContent='Pacchetto superiore al limite di 5 MB.';return;}msg.textContent='Lettura e verifica del pacchetto…';try{const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));const encoded=btoa(binary);const endpoint=file.name.toLowerCase().endsWith('.chronaurapkg')?'/components/import-official':'/components/upload';const payload=endpoint.endsWith('import-official')?{filename:file.name,data_base64:encoded}:{kind,filename:file.name,data_base64:encoded};const r=await post(endpoint,payload);msg.textContent=`Importato in quarantena: ${r.component.display_name||r.component.id} · SHA-256 ${String(r.component.sha256||'').slice(0,16)}…`;await refreshComponents();await refresh();}catch(e){msg.textContent=`Importazione rifiutata: ${e.message}`;}});
$('developer-capture')?.addEventListener('click',async()=>{const msg=$('developer-message');msg.textContent='Cattura Hardware Target…';try{const r=await developerPost('/developer/hardware-target/capture',{label:'Target audio locale'});msg.textContent=`Target registrato · ${r.hardware_target.fingerprint.slice(0,20)}…`;await refreshComponents();}catch(e){msg.textContent=`Cattura rifiutata: ${e.message}`;}});
$('developer-qualify')?.addEventListener('click',async()=>{const msg=$('developer-message'),file=$('developer-report-file')?.files?.[0],id=$('developer-qualify-id')?.value?.trim(),kind=$('developer-qualify-kind')?.value;if(!file||!id){msg.textContent='Selezionare report JSON e ID componente.';return;}try{const report=JSON.parse(await file.text());const r=await developerPost('/components/qualify',{kind,id,report});msg.textContent=`Runtime Qualified · ${r.component.display_name||id}`;await refreshComponents();await refresh();}catch(e){msg.textContent=`Qualifica rifiutata: ${e.message}`;}});
$('developer-promote')?.addEventListener('click',async()=>{const msg=$('developer-message'),id=$('developer-promote-id')?.value?.trim(),kind=$('developer-promote-kind')?.value;if(!id){msg.textContent='Inserire ID componente.';return;}try{const r=await developerPost('/components/promote',{kind,id});msg.textContent=`Pacchetto ufficiale firmato · ${r.official_release.sha256.slice(0,20)}… · ${r.official_release.path}`;}catch(e){msg.textContent=`Promozione rifiutata: ${e.message}`;}});
$('components-refresh')?.addEventListener('click',()=>refreshComponents());$('advisor-refresh')?.addEventListener('click',()=>refreshAdvisor());$('patchbay-save')?.addEventListener('click',async()=>{const msg=$('patchbay-validation');msg.textContent='Validazione e salvataggio…';try{const rate=Number($('patchbay-rate').value),graph={schema:'chronaura-patchbay/1',source:{endpoint_id:$('patchbay-source').value,channels:2,sample_rate:rate,sample_format:'S32_LE'},dsp:{block:'chronaura-dsp',enabled:true},destination:{endpoint_id:$('patchbay-destination').value,channels:2,sample_rate:rate,sample_format:'S32_LE'},conversions:[]};const result=await put('/patchbay/staged',{graph});msg.textContent=result.note||'Grafo staged.';set('patchbay-state','Valido · staged · non applicato');await refresh();}catch(e){msg.textContent=`Patchbay rifiutata: ${e.message}`;set('patchbay-state','Non valido');}});
$('patchbay-apply')?.addEventListener('click',async()=>{const msg=$('patchbay-runtime-state');msg.textContent='Applicazione al runtime virtuale…';try{const r=await post('/patchbay/apply',{});msg.textContent=r.runtime?.note||'Grafo virtuale applicato.';await refresh();}catch(e){msg.textContent=`Apply rifiutato: ${e.message}`;}});$('patchbay-stop')?.addEventListener('click',async()=>{const msg=$('patchbay-runtime-state');msg.textContent='Arresto grafo virtuale…';try{const r=await post('/patchbay/stop',{});msg.textContent=r.runtime?.note||'Grafo virtuale arrestato.';await refresh();}catch(e){msg.textContent=`Stop rifiutato: ${e.message}`;}});$('phase5-refresh')?.addEventListener('click',()=>refreshPhase5());$('phase5-run')?.addEventListener('click',()=>startPhase5());
$('devices-refresh')?.addEventListener('click',()=>refresh());
$('cpu-benchmark-run')?.addEventListener('click',startCpuBenchmark);$('cpu-benchmark-refresh')?.addEventListener('click',refreshCpuBenchmark);
$('cpu-scheduler-validate')?.addEventListener('click',()=>validateCpuScheduler().catch(error=>set('cpu-scheduler-message',`Validazione CPU non disponibile: ${error.message}`)));
$('cpu-scheduler-save')?.addEventListener('click',saveCpuScheduler);
$('cpu-scheduler-apply')?.addEventListener('click',applyCpuScheduler);
$('cpu-scheduler-rollback')?.addEventListener('click',rollbackCpuScheduler);
for(const id of ['cpu-capture','cpu-dsp','cpu-control','cpu-capture-priority','cpu-dsp-priority'])$(id)?.addEventListener('input',()=>{cpuSchedulerFormDirty=true;set('cpu-scheduler-message','Modifiche CPU locali non salvate.');});
$('simulation-toggle')?.addEventListener('click',toggleSimulation);
$('sandbox-engine-start')?.addEventListener('click',()=>sandboxEngineAction('start').catch(()=>{}));
$('sandbox-engine-load')?.addEventListener('click',()=>sandboxEngineAction('load',{input_relative_path:$('sandbox-wav-path').value.trim(),candidate_id:$('sandbox-filter-id').value.trim(),headroom_db:Number($('sandbox-headroom').value),eq:$('sandbox-eq').value,bits:24,dither:'tpdf'}).catch(()=>{}));
$('sandbox-engine-play')?.addEventListener('click',()=>sandboxEngineAction('play').catch(()=>{}));
$('sandbox-engine-pause')?.addEventListener('click',()=>sandboxEngineAction('pause').catch(()=>{}));
$('sandbox-engine-stop')?.addEventListener('click',()=>sandboxEngineAction('stop').catch(()=>{}));
$('sandbox-engine-restart')?.addEventListener('click',()=>sandboxEngineAction('restart').catch(()=>{}));
$('sandbox-engine-route')?.addEventListener('click',()=>sandboxEngineAction('route',{apply:true}).catch(()=>{}));
$('engine-start-top')?.addEventListener('click',()=>engineAction('start'));$('engine-stop-top')?.addEventListener('click',()=>engineAction('stop'));$('engine-apply')?.addEventListener('click',applyStaged);
$('analyzer-enable').addEventListener('click',()=>setAnalyzerMode('scope'));
$('analyzer-disable').addEventListener('click',()=>setAnalyzerMode('off'));
$('scope-channel')?.addEventListener('change',()=>redrawAnalyzerFromCache());
$('scope-zoom')?.addEventListener('change',()=>redrawAnalyzerFromCache());
// Scene convergence selector: writes the same ChronauraChannelMapper model
// (single source of truth) and redraws immediately from the retained peaks.
$('scene-format')?.addEventListener('change',ev=>{
 window.ChronauraChannelMapper?.setFormat(ev.target.value);
 renderSceneMap(lastVuPeakIn,lastVuPeakOut);
});
window.addEventListener('chronaura-format-change',()=>{renderSceneMap(lastVuPeakIn,lastVuPeakOut);renderVuMeters(lastVuPeakIn,lastVuPeakOut);});
$('vu-enable')?.addEventListener('click',()=>setVuEnabled(true));
$('vu-disable')?.addEventListener('click',()=>setVuEnabled(false));

// Virtual DAC Lab UI. All computational work is submitted to the separate offline worker.
const VDL='/virtual-dac-lab';
function vdlText(id,value){const e=$(id);if(e)e.textContent=value===undefined||value===null?'N/D':String(value);}
function vdlNode(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n;}
async function vdlSubmit(kind,payload,messageId){
 const msg=$(messageId);if(msg)msg.textContent='Invio al worker offline…';
 try{const result=await post(VDL+'/jobs',{kind,payload});if(msg)msg.textContent=`Job ${result.job_id} · avviato (Engine non modificato)`;await refreshVirtualDacLab();return result;}
 catch(e){if(msg)msg.textContent=`Job rifiutato: ${e.message}`;throw e;}
}
async function refreshVirtualDacLab(){
 try{
  const [health,jobs,candidates,sources]=await Promise.all([get(VDL+'/health'),get(VDL+'/jobs'),get(VDL+'/candidates'),get(VDL+'/sources')]);
  vdlText('vdl-worker-state',health.service||'Offline worker');vdlText('vdl-engine-state',health.engine_active?'ATTIVO · JOB BLOCCATI':'Fermo / non in riproduzione');vdlText('vdl-active-jobs',health.jobs_active);vdlText('vdl-workspace',health.workspace);
  vdlText('vdl-count-fir',candidates.filters?.length||0);vdlText('vdl-count-eq',candidates.eq?.length||0);vdlText('vdl-count-mod',candidates.modulators?.length||0);vdlText('vdl-count-other',(candidates.e30?.length||0)+(candidates.reference_curves?.length||0));
  renderVdlJobs(jobs.jobs||[]);renderVdlCandidates(candidates);renderVdlSources(sources);
  vdlText('vdl-worker-note',health.policy||'Worker separato; nessuna connessione con il DSP Engine.');
 }catch(e){vdlText('vdl-worker-state','API non disponibile');vdlText('vdl-worker-note',e.message);}
}
function renderVdlJobs(rows){
 const host=$('vdl-job-list');if(!host)return;host.replaceChildren();
 if(!rows.length){host.append(vdlNode('p','mutedline','Nessun job registrato.'));return;}
 for(const j of rows){const item=vdlNode('div','vdl-item');const info=vdlNode('div');info.append(vdlNode('b','',`${j.kind||'job'} · ${j.job_id||''}`));info.append(vdlNode('small','',`${j.state||'N/D'} · ${j.created_at||''}${j.error?' · '+j.error:''}`));if(j.result?.candidate_id)info.append(vdlNode('small','',`Candidate: ${j.result.candidate_id} · ${j.result.state||j.result.qualification_state||'offline'}`));item.append(info);const actions=vdlNode('div','vdl-item-actions');{const a=vdlNode('a','btn','Log');a.href=`${API}${VDL}/jobs/${encodeURIComponent(j.job_id)}/log`;a.target='_blank';a.rel='noopener';actions.append(a);}if(j.result?.output){const filename=String(j.result.output).split('/').pop();const renderUrl=`${API}${VDL}/renders/${encodeURIComponent(filename)}`;const a=vdlNode('a','btn','Scarica WAV renderizzato');a.href=renderUrl;a.setAttribute('download',filename);actions.append(a);const preview=vdlNode('audio','vdl-audio-preview');preview.controls=true;preview.preload='none';preview.src=renderUrl;preview.setAttribute('aria-label',`Anteprima audio ${filename}`);item.append(preview);} if(j.result?.export?.filename){const a=vdlNode('a','btn', 'Scarica ZIP');a.href=`${API}${VDL}/exports/${encodeURIComponent(j.result.export.filename)}`;a.setAttribute('download',j.result.export.filename);actions.append(a);}if(['running','queued','cancelling'].includes(j.state)){const b=vdlNode('button','btn','Annulla');b.type='button';b.addEventListener('click',async()=>{try{await post(`${VDL}/jobs/${j.job_id}/cancel`,{});await refreshVirtualDacLab();}catch(e){vdlText('vdl-worker-note',e.message);}});actions.append(b);}item.append(actions);host.append(item);}
}
function renderVdlCandidates(data){
 const host=$('vdl-candidate-list');if(!host)return;host.replaceChildren();let all=[];
 for(const [kind,items] of Object.entries(data)){for(const x of (items||[]))all.push({collection:kind,...x});}
 if(!all.length){host.append(vdlNode('p','mutedline','Nessun candidato o curva nel workspace.'));return;}
 for(const c of all.slice(0,40)){
  const id=c.candidate_id||c.curve_id||c.component_id||'N/D';
  const item=vdlNode('div','vdl-item');
  const info=vdlNode('div');
  info.append(vdlNode('b','',`${c.display_name||c.name||c.label||id}`));
  const valStatus=c.validation?.status||c.state||c.qualification_state||'offline';
  info.append(vdlNode('small','',`${c.kind||c.component_type||c.state||'artefatto'} · ${id} · validazione=${valStatus} · runtime_eligible=${c.runtime_eligible===true?'true':'false'}`));
  item.append(info);
  const actions=vdlNode('div','vdl-item-actions');
  if(c.candidate_id&&['filters','eq','modulators','e30'].includes(c.collection)){
   const b=vdlNode('button','btn','Valida');b.type='button';
   b.addEventListener('click',()=>vdlSubmit('validation.run',{candidate_id:id},'vdl-worker-note').catch(()=>{}));
   actions.append(b);
  }
  if(c.export?.filename){
   const a=vdlNode('a','btn','Scarica ZIP');
   a.href=`${API}${VDL}/exports/${encodeURIComponent(c.export.filename)}`;
   a.setAttribute('download',c.export.filename);
   actions.append(a);
  }
  if(c.candidate_id&&['filters','eq'].includes(c.collection)){
   const cm=vdlNode('button','btn','Usa in Component Manager');cm.type='button';
   cm.addEventListener('click',()=>{
    const kindSel=$('component-upload-kind');
    if(kindSel)kindSel.value=c.collection==='filters'?'filter':'eq';
    set('components-message',`Candidato selezionato dal Virtual DAC Lab: ${id}. Puoi importarlo o qualificarlo qui.`);
    showPage('components');
   });
   actions.append(cm);
  }
  item.append(actions);host.append(item);
 }
}
function renderVdlSources(data){
 const host=$('vdl-source-list');if(!host)return;host.replaceChildren();for(const x of (data.registered||[])){const d=vdlNode('div','vdl-item');const info=vdlNode('div');info.append(vdlNode('b','',`${x.filename} · ${x.source_id}`));info.append(vdlNode('small','',`${x.publisher||'Editore N/D'} · SHA-256 ${String(x.sha256||'').slice(0,20)}… · ${x.state}`));d.append(info);host.append(d);}for(const x of (data.inbox||[])){const d=vdlNode('div','vdl-item');d.append(vdlNode('div','',`Inbox: ${x.filename} · ${x.size_bytes} byte`));host.append(d);}if(!host.children.length)host.append(vdlNode('p','mutedline','Inbox vuota; copiare una fonte nel workspace/sources/inbox.'));
}
const VDL_UI_STATE_KEY='chronaura-vdl-ui-state-rev-s';
function bindVdlFormPersistence(){
 const root=$('page-virtual');if(!root)return;
 let saved={};try{saved=JSON.parse(localStorage.getItem(VDL_UI_STATE_KEY)||'{}');if(!saved||typeof saved!=='object'||Array.isArray(saved))saved={};}catch{saved={};}
 const controls=[...root.querySelectorAll('input[id],select[id],textarea[id]')].filter(el=>el.type!=='file');
 for(const el of controls){if(Object.prototype.hasOwnProperty.call(saved,el.id)){const value=saved[el.id];if(el.tagName==='SELECT'&&![...el.options].some(o=>o.value===String(value)))continue;el.value=String(value);}}
 const persist=()=>{const state={};for(const el of controls)state[el.id]=el.value;try{localStorage.setItem(VDL_UI_STATE_KEY,JSON.stringify(state));}catch{vdlText('vdl-worker-note','Memoria locale del browser non disponibile: i parametri restano validi solo nella sessione corrente.');}};
 controls.forEach(el=>{el.addEventListener('input',persist);el.addEventListener('change',persist);});
}
function setVdlTab(key,persist=true){
 const allowed=['design','bench','reference','dac'];if(!allowed.includes(key))key='design';
 document.querySelectorAll('[data-vdl-tab]').forEach(b=>{const active=b.dataset.vdlTab===key;b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active));});
 document.querySelectorAll('[data-vdl-panel]').forEach(p=>{const active=p.dataset.vdlPanel===key;p.hidden=!active;p.classList.toggle('active',active);});
 if(persist){try{localStorage.setItem('chronaura-vdl-active-tab-rev-s',key);}catch{}}
}
function bindVdlTabs(){
 document.querySelectorAll('[data-vdl-tab]').forEach(b=>b.addEventListener('click',()=>setVdlTab(b.dataset.vdlTab)));
 let active='design';try{active=localStorage.getItem('chronaura-vdl-active-tab-rev-s')||'design';}catch{}setVdlTab(active,false);
}
function createManualEqBand(initial={}){
 const host=$('vdl-eq-manual-bands');if(!host||host.children.length>=12){vdlText('vdl-eq-manual-message','Limite massimo: 12 bande.');return;}
 const row=vdlNode('div','vdl-item eq-band-row');
 const grid=vdlNode('div','formgrid');
 const enabled=document.createElement('input');enabled.type='checkbox';enabled.checked=initial.enabled!==false;
 const enabledLabel=vdlNode('label','field','Attiva');enabledLabel.append(enabled);
 const type=document.createElement('select');for(const [value,label] of [['peaking','Peaking'],['highpass','High-pass'],['highshelf','High-shelf']]){const o=document.createElement('option');o.value=value;o.textContent=label;type.append(o);}type.value=initial.type||'peaking';
 const typeLabel=vdlNode('label','field','Tipo filtro');typeLabel.append(type);
 const makeNumber=(label,value,min,max,step)=>{const l=vdlNode('label','field',label),i=document.createElement('input');i.type='number';i.value=String(value);i.min=String(min);i.max=String(max);i.step=String(step);i.required=true;l.append(i);return {label:l,input:i};};
 const freq=makeNumber('Frequenza (Hz)',initial.f??100,10,20000,1);
 const gain=makeNumber('Gain (dB)',initial.gain_db??0,-12,12,0.1);
 const q=makeNumber('Q / S',initial.q??0.707,0.25,8,0.01);
 const remove=vdlNode('button','btn','Rimuovi');remove.type='button';remove.addEventListener('click',()=>row.remove());
 const update=()=>{const hp=type.value==='highpass';gain.input.disabled=hp;if(hp)gain.input.value='0';};type.addEventListener('change',update);update();
 grid.append(enabledLabel,typeLabel,freq.label,gain.label,q.label);row.append(grid,remove);
 row._eqFields={enabled,type,freq:freq.input,gain:gain.input,q:q.input};host.append(row);
}
function collectManualEqBands(){
 const host=$('vdl-eq-manual-bands'),bands=[];
 for(const row of host?.querySelectorAll('.eq-band-row')||[]){const f=row._eqFields;if(!f||!f.enabled.checked)continue;bands.push({type:f.type.value,f:Number(f.freq.value),gain_db:Number(f.gain.value),q:Number(f.q.value)});}
 return bands;
}
function bindManualEqEditor(){
 const host=$('vdl-eq-manual-bands');if(!host)return;
 [[80,0.0,0.8],[1000,0.0,1.0],[8000,0.0,0.7]].forEach(([f,gain_db,q])=>createManualEqBand({f,gain_db,q}));
 $('vdl-eq-add-band')?.addEventListener('click',()=>createManualEqBand({f:1000,gain_db:0,q:1}));
 $('vdl-eq-manual-submit')?.addEventListener('click',async()=>{
  const bands=collectManualEqBands(),name=$('vdl-eq-manual-name').value.trim(),sample_rate=Number($('vdl-eq-manual-rate').value);
  if(!name||bands.length<1){vdlText('vdl-eq-manual-message','Inserire un nome e almeno una banda attiva.');return;}
  if(bands.length>12){vdlText('vdl-eq-manual-message','Sono consentite al massimo 12 bande.');return;}
  if(bands.some(b=>![b.f,b.gain_db,b.q].every(Number.isFinite))){vdlText('vdl-eq-manual-message','Parametri numerici non validi.');return;}
  await vdlSubmit('eq.manual',{name,bands,sample_rate,source_label:'Studio Virtual DAC Lab · manual parametric EQ'},'vdl-eq-manual-message').catch(()=>{});
 });
}
function bindVdlControls(){
 $('vdl-refresh')?.addEventListener('click',refreshVirtualDacLab);
 $('vdl-fir-preset')?.addEventListener('change',e=>{
  const p=e.target.value;
  if(p==='x8_ref'){$('vdl-fir-os').value='8';$('vdl-fir-taps').value='128';$('vdl-fir-rate').value='44100';$('vdl-fir-phase').value='linear';$('vdl-fir-atten').value='140';$('vdl-fir-stop').value='120';$('vdl-fir-name').value='ChronAura CAF x8 Reference';}
  else if(p==='x16_high'){$('vdl-fir-os').value='16';$('vdl-fir-taps').value='256';$('vdl-fir-rate').value='44100';$('vdl-fir-phase').value='minimum';$('vdl-fir-atten').value='160';$('vdl-fir-stop').value='140';$('vdl-fir-name').value='ChronAura CAF x16 High-Atten';}
 });
 $('vdl-fir-submit')?.addEventListener('click',()=>vdlSubmit('fir.design',{oversampling:Number($('vdl-fir-os').value),taps_per_phase:Number($('vdl-fir-taps').value),sample_rate:Number($('vdl-fir-rate').value),phase:$('vdl-fir-phase').value,attenuation_db:Number($('vdl-fir-atten').value),min_stopband_db:Number($('vdl-fir-stop').value),display_name:$('vdl-fir-name').value},'vdl-fir-message').catch(()=>{}));
 $('vdl-eq-submit')?.addEventListener('click',()=>vdlSubmit('eq.design',{measurement_text:$('vdl-eq-measurement').value,target_text:$('vdl-eq-target').value,sample_rate:Number($('vdl-eq-rate').value),max_bands:Number($('vdl-eq-bands').value),name:'ChronAura EQ candidate',source_label:'Studio Virtual DAC Lab · manual measurement'},'vdl-eq-message').catch(()=>{}));
 $('vdl-mod-submit')?.addEventListener('click',()=>{let coeffs=[];try{coeffs=$('vdl-mod-coeffs').value.trim()?JSON.parse($('vdl-mod-coeffs').value):[];if(!Array.isArray(coeffs))throw new Error('JSON deve essere un array');}catch(e){vdlText('vdl-mod-message',`Coefficienti non validi: ${e.message}`);return;}const rates=$('vdl-mod-rates').value;vdlSubmit('modulator.spec',{label:$('vdl-mod-label').value,topology:$('vdl-mod-topology').value,order:Number($('vdl-mod-order').value),oversampling:rates==='both'?[8,16]:[Number(rates)],quantizer_bits:1,ntf_coefficients:coeffs,notes:$('vdl-mod-notes').value},'vdl-mod-message').catch(()=>{});});
 $('vdl-dither-submit')?.addEventListener('click',()=>vdlSubmit('dither.stimulus',{distribution:$('vdl-dither-type').value,samples:Number($('vdl-dither-samples').value),seed:Number($('vdl-dither-seed').value)},'vdl-dither-message').catch(()=>{}));
 $('vdl-e30-submit')?.addEventListener('click',()=>vdlSubmit('e30.audit',{output_sample_rate_hz:Number($('vdl-e30-rate').value)},'vdl-e30-message').catch(()=>{}));
 $('vdl-source-register')?.addEventListener('click',()=>vdlSubmit('reference.register',{relative_path:$('vdl-source-path').value,source_url:$('vdl-source-url').value,publisher:$('vdl-source-publisher').value,author:$('vdl-source-author').value,notes:$('vdl-source-notes').value},'vdl-source-message').catch(()=>{}));
 $('vdl-source-upload')?.addEventListener('click',async()=>{const file=$('vdl-source-file')?.files?.[0];if(!file){vdlText('vdl-source-upload-message','Selezionare un file.');return;}if(file.size>10000000){vdlText('vdl-source-upload-message','File oltre il limite di 10 MB.');return;}if(file.name.toLowerCase().endsWith('.wav')&&file.type&&!['audio/wav','audio/x-wav','audio/wave','audio/vnd.wave',''].includes(file.type)){vdlText('vdl-source-upload-message','Formato WAV non riconosciuto dal browser.');return;}try{const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));const r=await post(VDL+'/sources/upload',{filename:file.name,data_base64:btoa(binary)});vdlText('vdl-source-upload-message',`Caricato in inbox: ${r.filename} · ${r.size_bytes} byte`);if($('vdl-source-path'))$('vdl-source-path').value=file.name;await refreshVirtualDacLab();}catch(e){vdlText('vdl-source-upload-message',`Upload rifiutato: ${e.message}`);}});
 $('vdl-digitize-submit')?.addEventListener('click',()=>{const box=$('vdl-digitize-box').value.split(',').map(Number),rgb=$('vdl-digitize-rgb').value.split(',').map(Number);if(box.length!==4||rgb.length!==3||!box.every(Number.isInteger)||!rgb.every(Number.isInteger)){vdlText('vdl-digitize-message','Coordinate o RGB non validi.');return;}vdlSubmit('reference.digitize',{source_id:$('vdl-digitize-source').value.trim(),plot_box_px:box,x_min:Number($('vdl-digitize-xmin').value),x_max:Number($('vdl-digitize-xmax').value),y_min:Number($('vdl-digitize-ymin').value),y_max:Number($('vdl-digitize-ymax').value),x_scale:$('vdl-digitize-scale').value,curve_rgb:rgb,tolerance:Number($('vdl-digitize-tolerance').value),x_unit:'Hz',y_unit:'dB'},'vdl-digitize-message').catch(()=>{});});
 $('vdl-render-submit')?.addEventListener('click',()=>vdlSubmit('render.wav',{input_relative_path:$('vdl-render-input').value.trim(),candidate_id:$('vdl-render-candidate').value.trim(),headroom_db:Number($('vdl-render-headroom').value)},'vdl-render-message').catch(()=>{}));
 $('vdl-render-cpp-submit')?.addEventListener('click',()=>vdlSubmit('render.cpp.wav',{input_relative_path:$('vdl-render-input').value.trim(),candidate_id:$('vdl-render-candidate').value.trim(),headroom_db:Number($('vdl-render-headroom').value),eq:$('vdl-cpp-eq').value,bits:Number($('vdl-cpp-bits').value),dither:$('vdl-cpp-dither').value},'vdl-render-message').catch(()=>{}));
 $('vdl-validate-submit')?.addEventListener('click',()=>vdlSubmit('validation.run',{candidate_id:$('vdl-validate-id').value.trim()},'vdl-validate-message').catch(()=>{}));
 $('vdl-e30-comp-submit')?.addEventListener('click',()=>vdlSubmit('e30.compensation',{response_csv:$('vdl-e30-csv').value.trim(),metadata_json:$('vdl-e30-meta').value.trim(),max_boost_db:Number($('vdl-e30-boost').value),taps:Number($('vdl-e30-taps').value)},'vdl-e30-comp-message').catch(()=>{}));
}
bindManualEqEditor();
bindVdlControls();
bindVdlTabs();
bindVdlFormPersistence();

function setMobileNavOpen(open,restoreFocus=false){
 const menu=$('mobile-menu');
 document.body.classList.toggle('mobile-nav-open',open);
 $('nav-backdrop').hidden=!open;
 menu.setAttribute('aria-expanded',String(open));
 menu.setAttribute('aria-label',open?'Chiudi navigazione':'Apri navigazione');
 if(open)$('mobile-nav-close').focus();
 else if(restoreFocus)menu.focus();
}
$('mobile-menu').addEventListener('click',()=>setMobileNavOpen(!document.body.classList.contains('mobile-nav-open')));
$('mobile-nav-close').addEventListener('click',()=>setMobileNavOpen(false,true));
$('nav-backdrop').addEventListener('click',()=>setMobileNavOpen(false,true));
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&document.body.classList.contains('mobile-nav-open'))setMobileNavOpen(false,true);});
window.addEventListener('resize',()=>{if(window.innerWidth>700)setMobileNavOpen(false);});
const workspaceGroups={rack:{label:'Rack',pages:['overview','devices']},config:{label:'Config',pages:['dsp','profiles','components']},lab:{label:'AudioLab',pages:['lab','virtual','tests']},system:{label:'System',pages:['system','advisor']}};
const pageWorkspace={overview:'rack',devices:'rack',dsp:'config',profiles:'config',components:'config',lab:'lab',virtual:'lab',tests:'lab',system:'system',advisor:'system'};
const workspaceTabs=$('workspace-tabs');
function renderWorkspaceTabs(group){const config=workspaceGroups[group];if(!config)return;workspaceTabs.replaceChildren();const advanced=document.body.classList.contains('advanced-mode');const visiblePages=config.pages.filter(page=>{const panel=$('page-'+page);return panel&&(!panel.classList.contains('advanced-only')||advanced);});for(const page of visiblePages){const panel=$('page-'+page);const button=document.createElement('button');button.type='button';button.className='workspace-tab';button.dataset.contextPage=page;button.setAttribute('aria-controls',panel.id);button.setAttribute('aria-current',panel.classList.contains('show')?'page':'false');button.textContent=titles[page]||page;button.addEventListener('click',()=>activatePage(page));workspaceTabs.append(button);}workspaceTabs.hidden=visiblePages.length<2;}
function activatePage(page,anchor){const panel=$('page-'+page);if(!panel)return;if(panel.classList.contains('advanced-only')&&document.body.classList.contains('base-mode'))return;document.querySelectorAll('.panel').forEach(x=>x.classList.remove('show'));panel.classList.add('show');document.body.classList.toggle('test-observer-page',page==='tests');const group=pageWorkspace[page]||'rack';document.querySelectorAll('.nav button[data-page]').forEach(x=>{const active=pageWorkspace[x.dataset.page]===group;x.classList.toggle('active',active);if(active)x.setAttribute('aria-current','page');else x.removeAttribute('aria-current');});renderWorkspaceTabs(group);workspaceTabs.querySelectorAll('[data-context-page]').forEach(x=>{const active=x.dataset.contextPage===page;x.classList.toggle('active',active);x.setAttribute('aria-current',active?'page':'false');});$('crumb').textContent=(workspaceGroups[group]?.label||'')+' / '+(titles[page]||page);if(page==='lab')refreshAnalyzer();if(page==='advisor')refreshCpuBenchmark();if(page==='tests')refreshTestObserver();if(page==='virtual'){refreshVirtualDacLab();let tab='design';try{tab=localStorage.getItem('chronaura-vdl-active-tab-rev-s')||'design';}catch{}setVdlTab(tab,false);}setMobileNavOpen(false);if(anchor){const target=$(anchor);target?.scrollIntoView({behavior:'smooth',block:'start'});}}
document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>activatePage(b.dataset.page)));
document.querySelectorAll('[data-goto]').forEach(b=>b.addEventListener('click',()=>activatePage(b.dataset.goto,b.dataset.anchor||null)));
function setUiMode(mode){const chosen=mode==='advanced'?'advanced':'base';document.body.classList.toggle('advanced-mode',chosen==='advanced');if(window.ChronauraPhysicalPatchbay)ChronauraPhysicalPatchbay.setMode(chosen==='advanced'?'advanced':'simple');document.body.classList.toggle('base-mode',chosen==='base');document.querySelectorAll('[data-mode]').forEach(x=>{const active=x.dataset.mode===chosen;x.classList.toggle('on',active);x.setAttribute('aria-pressed',String(active));});try{localStorage.setItem('chronaura-ui-mode',chosen);}catch{}const active=document.querySelector('.panel.show');if(chosen==='base'&&active?.classList.contains('advanced-only'))activatePage('overview');else{const group=pageWorkspace[active?.id?.replace('page-','')]||'rack';renderWorkspaceTabs(group);}}
document.querySelectorAll('[data-mode]').forEach(b=>b.addEventListener('click',()=>setUiMode(b.dataset.mode)));
let initialUiMode='base';try{initialUiMode=localStorage.getItem('chronaura-ui-mode')||'base';}catch{}setUiMode(initialUiMode);
activatePage('overview');
for(const host of [$('chain'),$('chain-bypassed')])host?.addEventListener('click',ev=>{const node=ev.target.closest('[data-node]');if(!node)return;selectedPipelineNode=node.dataset.node;document.querySelectorAll('[data-node]').forEach(x=>x.classList.toggle('selected',x===node));$('nodeinfo').textContent=node.dataset.info||'Stadio selezionato.';});
if('serviceWorker' in navigator && location.protocol.startsWith('http')) navigator.serviceWorker.register('/sw.js').catch(()=>{});
function bindPlayerHome(){
 if(window.ChronauraPlayerHome)ChronauraPlayerHome.bind();
 if(window.ChronauraChannelMapper)ChronauraChannelMapper.bind();
}
bindPlayerHome();
// QA-OP-01 (2026-12-11): Rack chain must re-render immediately on Stereo<->Multicanale
// toggle; previously it only updated on the 3s polling refresh, so the stereo chain
// stayed visible in multichannel until the next poll (operator-visible defect).
new MutationObserver(()=>{if(_lastPipelineArgs)renderPipeline(_lastPipelineArgs);})
  .observe(document.body,{attributes:true,attributeFilter:['data-processing-mode']});
refresh();refreshCpuBenchmark();setInterval(refresh,3000);setInterval(()=>{if(document.body.classList.contains('test-observer-page'))refreshTestObserver();},3000);setInterval(refreshAnalyzer,900);setInterval(refreshCpuBenchmark,5000);

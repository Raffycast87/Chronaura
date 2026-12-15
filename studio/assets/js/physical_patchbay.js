const api = async (path, body, method) => {
  const response = await fetch(path, {
    method: method || (body ? "POST" : "GET"),
    headers: body ? {"Content-Type":"application/json"} : {},
    body: body ? JSON.stringify(body) : undefined, cache:"no-store"
  });
  const data = await response.json();
  if (!response.ok) {
    try { globalThis.ChronauraHud?.setPersistent("api-error-" + path, { severity: "block", title: "Operazione rifiutata", hint: data.error || ("HTTP " + response.status), detail: "Patchbay " + path + " · HTTP " + response.status }); } catch (e) {}
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
};
const byId = id => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const state = {ports:[], connections:[], selectedOut:"", selectedIn:"", selectedPort:null,
  pendingConnection:null, pendingValidation:null};
const result = byId("physical-result"), inspector = byId("physical-inspector");
const panelSpecs = {
  "xfi-hd-sb1240": {
    rear:{ratio:704/170, ports:{
      "xfi:rear:line-in":{x:26.9,y:53.5,kind:"analog",short:"LINE IN · L/R"},
      "xfi:rear:line-out":{x:48.9,y:53.5,kind:"analog",short:"LINE OUT · L/R"},
      "xfi:rear:optical-in":{x:64.35,y:53.5,kind:"optical",short:"OPTICAL IN"},
      "xfi:rear:optical-out":{x:75.45,y:53.5,kind:"optical",short:"OPTICAL OUT"},
      "xfi:rear:usb":{x:89.5,y:53.5,kind:"usb",short:"USB"}
    }},
    front:{ratio:798/170,ports:{
      "xfi:front:headphone-out":{x:67.45,y:53.5,kind:"analog",short:"HEADPHONE OUT"},
      "xfi:front:mic-in":{x:83.45,y:53.5,kind:"analog",short:"MIC IN"}
    }}
  },
  "topping-e30":{rear:{ratio:798/250,ports:{
    "e30:rear:rca-out":{x:21.9,y:52,kind:"analog",short:"RCA OUT · L/R"},
    "e30:rear:coax-in":{x:42.5,y:52,kind:"coax",short:"COAX IN"},
    "e30:rear:optical-in":{x:56.8,y:52,kind:"optical",short:"OPTICAL IN"},
    "e30:rear:usb":{x:71.0,y:52,kind:"usb",short:"USB · XMOS"}
  }}}
};
function loadExternalDevices(){try{return JSON.parse(localStorage.getItem("chronaura_external_devices_v1")||"[]");}catch{return [];}}
function saveExternalDevices(list){try{localStorage.setItem("chronaura_external_devices_v1",JSON.stringify(list));}catch{}}
function systemCardsAsDevices(){
  const cards=rackState.devices?.cards||[];
  const out=[],virtualPorts=[],virtualNames=[];
  for(const card of cards){
    const cid=String(card.id||card.name||"");
    const cname=String(card.name||cid);
    if(!cid||/xfi|sb1240|topping|e30/i.test(cid+" "+cname))continue;
    const isSystemOrVirtual=/realtek|intel|amd|nvidia|steam|virtual|cable|built-in|internal|high definition|default/i.test(cname+" "+cid);
    const targetList=isSystemOrVirtual?virtualPorts:[];
    if(isSystemOrVirtual&&!virtualNames.includes(cname))virtualNames.push(cname);
    for(const ep of (card.endpoints||[])){
      const dir=String(ep.direction||"").toLowerCase()==="capture"?"in":"out";
      const epName=String(ep.label||ep.id||"Endpoint");
      const low=(cname+" "+epName).toLowerCase();
      const conn=/hdmi|displayport|nvidia|amd/.test(low)?"hdmi":(/spdif|optical|toslink/.test(low)?"toslink":"jack_35");
      const label=`${cname.split("(")[0].trim()} · ${epName}`;
      targetList.push({id:`sys-${cid}:${dir}:${ep.id||targetList.length}`,label,connector:conn,direction:dir,protocol:"system_audio",signal_domain:conn==="jack_35"?"analog":"digital",status:"CAPABILITY"});
    }
    if(!isSystemOrVirtual){
      if(!targetList.length)targetList.push({id:`sys-${cid}:out:0`,label:`${cname} · OUT`,connector:"jack_35",direction:"out",protocol:"system_audio",signal_domain:"analog",status:"CAPABILITY"});
      out.push({id:`sys-${cid}`,name:cname,system:true,panels:{rear:targetList}});
    }
  }
  if(virtualPorts.length)out.push({id:"sys-virtual-hub",name:virtualNames.join(" + ")||"Audio di Sistema",system:true,panels:{rear:virtualPorts}});
  return out;
}
function allDevices(){return [...state.ports,...systemCardsAsDevices(),...(state.externalDevices||loadExternalDevices())];}
function allPorts(){return allDevices().flatMap(d=>Object.entries(d.panels).flatMap(([panel,ports])=>ports.map(p=>({...p,device_id:d.id,device_name:d.name,panel}))));}
function getPort(id){return allPorts().find(p=>p.id===id);}
function portLabel(p){return `${p.device_name} · ${p.panel==="rear"?"Posteriore":"Frontale"} · ${p.label}`;}
function setResult(data){
  const status=data.status||(data.compatible?"COMPATIBLE":data.valid?"COMPATIBLE":"INCOMPATIBLE");
  result.className=`notice ${status==="COMPATIBLE"?"info":status==="INCOMPATIBLE"?"danger":""}`;
  result.textContent=`${status}: ${data.reason||"Verifica completata."}`;
}
function showInspector(p){
  state.selectedPort=p.id; inspector.replaceChildren();
  const title=document.createElement("b"); title.textContent=`Port Inspector · ${p.label}`;
  const linked=state.connections.filter(c=>c.source_port_id===p.id||c.destination_port_id===p.id);
  const defaultRole=linked.length?(p.direction==="in"?"capture":"playback"):"unassigned";
  state.dspRoles=state.dspRoles||{};
  state.inputModes=state.inputModes||{};
  const currentRole=state.dspRoles[p.id]??defaultRole;
  const isActive=currentRole!=="unassigned";
  const statusBadge=document.createElement("span");
  statusBadge.style.cssText=`margin-left:8px;padding:2px 8px;border-radius:999px;font-size:0.8em;font-weight:600;background:${isActive?"#14532d":"#334155"};color:${isActive?"#86efac":"#cbd5e1"};`;
  statusBadge.textContent=isActive?"ATTIVA nel DSP":"NON ATTIVA";
  const roleLabel=document.createElement("label");
  roleLabel.style.cssText="display:inline-flex;align-items:center;gap:6px;margin-left:8px;font-size:0.9em;";
  roleLabel.textContent="Ruolo DSP:";
  const roleSelect=document.createElement("select");
  for(const [val,txt] of [["unassigned","Non assegnato"],["capture","Capture (in ascolto DSP)"],["playback","Playback (uscita DSP)"],["monitor","Monitor"]]){
    roleSelect.add(new Option(txt,val,false,val===currentRole));
  }
  roleSelect.addEventListener("change",()=>{state.dspRoles[p.id]=roleSelect.value;showInspector(p);renderAdvanced();});
  roleLabel.append(roleSelect);
  const extraControls=[];
  if(p.id==="xfi:rear:line-in"){
    const modeLabel=document.createElement("label");
    modeLabel.style.cssText="display:inline-flex;align-items:center;gap:6px;margin-left:8px;font-size:0.9em;";
    modeLabel.textContent="Ingresso:";
    const modeSelect=document.createElement("select");
    const curMode=state.inputModes[p.id]??"line";
    for(const [val,txt] of [["line","Line (standard)"],["phono","Phono (RIAA / ADC Creative)"]]){
      modeSelect.add(new Option(txt,val,false,val===curMode));
    }
    modeSelect.addEventListener("change",()=>{state.inputModes[p.id]=modeSelect.value;});
    modeLabel.append(modeSelect);
    extraControls.push(modeLabel);
  }
  const linkText=linked.length
    ? linked.map(c=>c.source_port_id===p.id?`→ ${c.destination_port_id}`:`← ${c.source_port_id}`).join(", ")
    : "Nessun collegamento";
  const details=document.createElement("span");
  details.textContent=`Patchbay: ${linkText} | ${p.device_name} | Pannello ${p.panel==="rear"?"posteriore":"frontale"} | Direzione ${p.direction.toUpperCase()} | Connettore ${p.connector} | Protocollo ${p.protocol} | Dominio ${p.signal_domain} | Stato ${p.status}. CAPABILITY indica una capacità dichiarata, non una connessione negoziata o attiva.`;
  inspector.append(title,statusBadge,roleLabel,...extraControls,details);
  inspector.style.border="1px solid #38bdf8";
  inspector.scrollIntoView({behavior:"smooth",block:"nearest"});
  document.querySelectorAll(".physical-port-hotspot").forEach(b=>b.classList.toggle("selected",b.dataset.portId===p.id));
}
function syncSimpleFromGraph(){
  // Base mode is a compact view of the same persisted graph used by Advanced.
  // When multiple cables exist, Base focuses on the most recently edited cable.
  const primary=state.connections[state.connections.length-1];
  if(primary){state.selectedOut=primary.source_port_id;state.selectedIn=primary.destination_port_id;}
  else{
    const outs=allPorts().filter(p=>p.direction==="out"),ins=allPorts().filter(p=>p.direction==="in");
    state.selectedOut=outs.find(p=>p.id==="e30:rear:rca-out")?.id??outs[0]?.id??"";
    state.selectedIn=ins.find(p=>p.id==="xfi:rear:line-in")?.id??ins[0]?.id??"";
  }
}
function renderSimple(){
  const source=byId("physical-source"),destination=byId("physical-destination"); source.replaceChildren();destination.replaceChildren();
  const outs=allPorts().filter(p=>p.direction==="out"),ins=allPorts().filter(p=>p.direction==="in");
  for(const p of outs)source.add(new Option(portLabel(p),p.id));
  for(const p of ins)destination.add(new Option(portLabel(p),p.id));
  syncSimpleFromGraph();
  source.value=state.selectedOut;destination.value=state.selectedIn;
  updateSimpleSummary();
}
function updateSimpleSummary(){
  const count=state.connections.length;
  const summary=byId("physical-simple-summary");
  if(summary)summary.textContent=count>1
    ? `Patch Bay condivisa · ${count} collegamenti salvati. La modalità Base mostra il collegamento modificato più recentemente.`
    : count===1 ? "Patch Bay condivisa · 1 collegamento salvato."
    : "Nessun collegamento salvato. La selezione corrente è un'anteprima finché non la confermi.";
}
function updatePendingFromSimple(){
  state.selectedOut=byId("physical-source").value;
  state.selectedIn=byId("physical-destination").value;
  state.pendingConnection=state.selectedOut&&state.selectedIn
    ? {source_port_id:state.selectedOut,destination_port_id:state.selectedIn}:null;
  state.pendingValidation=null;
  updateSimpleSummary();
  result.className="notice info";
  result.textContent="Anteprima aggiornata: passando ad Advanced vedrai il cavo tratteggiato. Conferma il collegamento per salvarlo nella Patch Bay condivisa.";
  renderCables();
}
function svgEl(tag,attrs={}){const e=document.createElementNS(NS,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));return e;}
function chassisSvg(deviceId,panel){
  const spec=panelSpecs[deviceId][panel],w=1000,h=Math.round(w/spec.ratio);
  const svg=svgEl("svg",{viewBox:`0 0 ${w} ${h}`,role:"img","aria-label":`${deviceId} pannello ${panel}`});
  const defs=svgEl("defs"),g=svgEl("linearGradient",{id:`metal-${deviceId}-${panel}`,x1:"0",y1:"0",x2:"0",y2:"1"});
  [["0%","#555b63"],["18%","#242a31"],["52%","#11151a"],["86%","#30363d"],["100%","#090c10"]].forEach(([o,c])=>g.append(svgEl("stop",{offset:o,"stop-color":c})));
  defs.append(g);
  const shine=svgEl("linearGradient",{id:`shine-${deviceId}-${panel}`,x1:"0",y1:"0",x2:"1",y2:"0"});
  [["0%","#ffffff22"],["50%","#ffffff05"],["100%","#00000055"]].forEach(([o,c])=>shine.append(svgEl("stop",{offset:o,"stop-color":c})));
  defs.append(shine);svg.append(defs);
  svg.append(svgEl("rect",{x:8,y:14,width:984,height:h-28,rx:deviceId==="topping-e30"?35:22,fill:`url(#metal-${deviceId}-${panel})`,stroke:"#77818c","stroke-width":3}));
  svg.append(svgEl("rect",{x:14,y:20,width:972,height:h-40,rx:deviceId==="topping-e30"?29:17,fill:`url(#shine-${deviceId}-${panel})`,stroke:"#05080b","stroke-width":2}));
  svg.append(svgEl("path",{d:`M25 ${h-29} H975`,stroke:"#aab2bb","stroke-opacity":".22","stroke-width":3}));
  if(deviceId==="xfi-hd-sb1240"&&panel==="front"){
    svg.append(svgEl("circle",{cx:150,cy:h/2,r:48,fill:"#0b0d10",stroke:"#7c838c","stroke-width":5}));
    svg.append(svgEl("circle",{cx:150,cy:h/2,r:39,fill:"#343a42",stroke:"#111","stroke-width":3}));
    svg.append(svgEl("path",{d:`M150 ${h/2-34} L150 ${h/2+34} M116 ${h/2} H184`,stroke:"#aeb5bc","stroke-opacity":".28"}));
    const t=svgEl("text",{x:214,y:h/2+7,fill:"#d9dce0","font-size":24,"font-family":"Arial"});t.textContent="VOLUME";svg.append(t);
  }
  for(const p of allPorts().filter(p=>p.device_id===deviceId&&p.panel===panel)){
    const pos=spec.ports[p.id]; if(!pos)continue;
    const cx=w*pos.x/100,cy=h*pos.y/100;
    if(p.connector==="rca_pair"){
      const offset=deviceId==="topping-e30"?69:55;
      const colors=deviceId==="topping-e30"?["#c72d36","#e5e8ec"]:["#e5e8ec","#c72d36"];
      for(const [dx,color] of [[-offset,colors[0]],[offset,colors[1]]]){
        const px=cx+dx, radius=27;
        svg.append(svgEl("circle",{cx:px,cy,r:radius+8,fill:"#050709",stroke:"#818a94","stroke-width":4}));
        svg.append(svgEl("circle",{cx:px,cy,r:radius,fill:"#252a30",stroke:"#080a0c","stroke-width":5}));
        svg.append(svgEl("circle",{cx:px,cy,r:radius-8,fill:color,stroke:"#d5d9de","stroke-width":2}));
        svg.append(svgEl("circle",{cx:px,cy,r:radius-16,fill:"#11151a",stroke:"#050608","stroke-width":3}));
        svg.append(svgEl("circle",{cx:px,cy,r:5,fill:"#020304"}));
      }
    }else if(pos.kind==="analog"||pos.kind==="coax"){
      const radius=pos.kind==="coax"?38:31;
      svg.append(svgEl("circle",{cx,cy,r:radius+8,fill:"#050709",stroke:"#818a94","stroke-width":4}));
      svg.append(svgEl("circle",{cx,cy,r:radius,fill:"#252a30",stroke:"#080a0c","stroke-width":5}));
      svg.append(svgEl("circle",{cx,cy,r:radius-9,fill:pos.kind==="coax"?"#d6a914":"#b18b32",stroke:"#d5d9de","stroke-width":2}));
      svg.append(svgEl("circle",{cx,cy,r:radius-17,fill:"#11151a",stroke:"#050608","stroke-width":3}));
      svg.append(svgEl("circle",{cx,cy,r:6,fill:"#020304"}));
    }else{
      svg.append(svgEl("rect",{x:cx-32,y:cy-34,width:64,height:68,rx:7,fill:"#050709",stroke:"#8b949e","stroke-width":4}));
      svg.append(svgEl("rect",{x:cx-23,y:cy-25,width:46,height:50,rx:4,fill:"#151b21",stroke:"#343c45","stroke-width":3}));
      svg.append(svgEl("path",{d:`M${cx-17} ${cy+15} L${cx} ${cy+26} L${cx+17} ${cy+15}`,fill:"none",stroke:"#65717d","stroke-width":3}));
    }
    const label=svgEl("text",{x:cx,y:h-30,"text-anchor":"middle",fill:"#d7dce2","font-size":18,"font-family":"Arial","letter-spacing":1});label.textContent=pos.short;svg.append(label);
  }
  return svg;
}
function createPanel(device,panel,ports){
  const wrap=document.createElement("div");wrap.className="physical-panel-wrap";
  const head=document.createElement("div");head.className="physical-panel-heading";head.textContent=panel==="rear"?"PANNELLO POSTERIORE":"PANNELLO FRONTALE";wrap.append(head);
  const spec=panelSpecs[device.id]?.[panel];
  const ratio=spec?spec.ratio:798/170;
  const stage=document.createElement("div");stage.className="physical-panel-stage";stage.style.aspectRatio=String(ratio);stage.dataset.device=device.id;stage.dataset.panel=panel;
  let panelSvg;
  if(spec){panelSvg=chassisSvg(device.id,panel);}
  else{
    panelSvg=svgEl("svg",{viewBox:"0 0 798 170",class:"physical-chassis-svg"},[svgEl("rect",{x:6,y:6,width:786,height:158,rx:12,fill:"#111827",stroke:"#334155","stroke-width":2})]);
    ports.forEach((p,idx)=>{
      const xPct=ports.length===1?50:18+(idx*(64/(ports.length-1)));
      const cx=798*xPct/100,cy=88;
      if(p.connector==="rca_pair"){
        for(const [dx,col] of [[-24,"#eceef1"],[24,"#d64545"]]){
          panelSvg.append(svgEl("circle",{cx:cx+dx,cy,r:20,fill:"#232830",stroke:"#9aa3ad","stroke-width":2}),svgEl("circle",{cx:cx+dx,cy,r:12,fill:col,stroke:"#1b2026","stroke-width":2}),svgEl("circle",{cx:cx+dx,cy,r:4,fill:"#101318"}));
        }
      }else if(p.connector==="toslink"){
        panelSvg.append(svgEl("rect",{x:cx-18,y:cy-18,width:36,height:36,rx:4,fill:"#1e293b",stroke:"#94a3b8","stroke-width":2}),svgEl("rect",{x:cx-9,y:cy-9,width:18,height:18,rx:2,fill:"#0f172a",stroke:"#42b8e8","stroke-width":1.5}));
      }else if(p.connector==="rca_coax"){
        panelSvg.append(svgEl("circle",{cx,cy,r:24,fill:"#232830",stroke:"#d6a914","stroke-width":2.5}),svgEl("circle",{cx,cy,r:14,fill:"#d6a914",stroke:"#1b2026","stroke-width":2}),svgEl("circle",{cx,cy,r:5,fill:"#101318"}));
      }else if(p.connector==="hdmi"){
        panelSvg.append(svgEl("rect",{x:cx-24,y:cy-12,width:48,height:24,rx:4,fill:"#0f172a",stroke:"#94a3b8","stroke-width":2}),svgEl("rect",{x:cx-16,y:cy-3,width:32,height:6,rx:1,fill:"#38bdf8"}));
      }else{
        panelSvg.append(svgEl("circle",{cx,cy,r:22,fill:"#1e293b",stroke:"#94a3b8","stroke-width":2}),svgEl("circle",{cx:cx-7,cy:cy-4,r:3,fill:"#cbd5e1"}),svgEl("circle",{cx:cx+7,cy:cy-4,r:3,fill:"#cbd5e1"}),svgEl("circle",{cx,cy:cy+7,r:3,fill:"#cbd5e1"}));
      }
      const shortLbl=p.label.length>16?p.label.slice(0,15)+"…":p.label;
      const lbl=svgEl("text",{x:cx,y:148,"text-anchor":"middle",fill:"#d7dce2","font-size":11,"font-family":"Arial"});lbl.textContent=shortLbl;panelSvg.append(lbl);
    });
  }
  stage.append(panelSvg);
  for(let idx=0;idx<ports.length;idx++){
    const p=ports[idx];
    const pos=spec?spec.ports[p.id]:{x:ports.length===1?50:18+(idx*(64/(ports.length-1))),y:52};
    if(!pos)continue;
    const b=document.createElement("button");b.type="button";b.className=`physical-port-hotspot ${p.direction} ${p.signal_domain}`;b.dataset.portId=p.id;
    const roleNow=(state.dspRoles&&state.dspRoles[p.id])||(state.connections.some(c=>c.source_port_id===p.id||c.destination_port_id===p.id)?(p.direction==="in"?"capture":"playback"):"unassigned");
    const roleColor=roleNow==="capture"?"#22c55e":roleNow==="playback"?"#38bdf8":roleNow==="monitor"?"#f59e0b":"";
    b.style.left=`${pos.x}%`;b.style.top=`${pos.y}%`;b.title=`${p.label} — ${roleNow==="unassigned"?"NON ATTIVA nel DSP":roleNow.toUpperCase()+" DSP"} (clicca per modificare)`;b.setAttribute("aria-label",`${p.direction} ${p.label}`);
    const dirBadge=p.connector==="usb_audio"||p.direction==="bidir"?"USB":(p.direction==="out"?"OUT":"IN");
    b.innerHTML=`<span class="hotspot-ring"${roleColor?` style="border-color:${roleColor};box-shadow:0 0 8px ${roleColor};"`:""}></span><span class="hotspot-direction">${dirBadge}</span>`;
    b.draggable=p.direction==="out";
    b.addEventListener("click",()=>showInspector({...p,device_name:device.name,panel}));
    b.addEventListener("dragstart",e=>{e.dataTransfer.setData("text/plain",p.id);e.dataTransfer.effectAllowed="link";});
    b.addEventListener("dragover",e=>{if(p.direction==="in"){e.preventDefault();b.classList.add("drop-target");}});
    b.addEventListener("dragleave",()=>b.classList.remove("drop-target"));
    b.addEventListener("drop",async e=>{
      e.preventDefault();b.classList.remove("drop-target");const source=e.dataTransfer.getData("text/plain");
      if(!source)return;await addConnection(source,p.id);
    });
    stage.append(b);
  }
  wrap.append(stage);return wrap;
}
function renderAdvanced(){
  state.externalDevices=state.externalDevices||loadExternalDevices();
  const board=byId("physical-device-board");board.replaceChildren();
  const bar=document.createElement("div");
  bar.style.cssText="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;";
  const addBtn=document.createElement("button");addBtn.type="button";addBtn.className="btn";addBtn.textContent="+ Aggiungi dispositivo esterno";
  bar.append(addBtn);
  addBtn.addEventListener("click",()=>{
    if(bar.querySelector(".ext-dev-form"))return;
    const form=document.createElement("div");form.className="ext-dev-form";
    form.style.cssText="display:flex;flex-wrap:wrap;gap:6px;align-items:center;";
    const nameIn=document.createElement("input");nameIn.type="text";nameIn.placeholder="Es. Lettore CD / Pre";nameIn.style.cssText="padding:4px 8px;";
    const dirSel=document.createElement("select");dirSel.add(new Option("Sorgente (OUT)","out"));dirSel.add(new Option("Destinazione (IN)","in"));
    const connSel=document.createElement("select");
    for(const [v,t] of [["rca_pair","RCA L/R"],["toslink","Optical TOSLINK"],["rca_coax","Coax S/PDIF"],["xlr_pair","XLR Bilanciato"],["hdmi","HDMI Audio"]])connSel.add(new Option(t,v));
    const saveBtn=document.createElement("button");saveBtn.type="button";saveBtn.className="btn";saveBtn.textContent="Aggiungi";
    const cancelBtn=document.createElement("button");cancelBtn.type="button";cancelBtn.className="btn";cancelBtn.textContent="Annulla";
    saveBtn.addEventListener("click",()=>{
      const nm=(nameIn.value||"").trim();if(!nm)return;
      const id="ext-"+Date.now().toString(36);
      const dir=dirSel.value,conn=connSel.value;
      const proto=conn==="toslink"||conn==="rca_coax"?"spdif":"analog_line";
      const dom=conn==="toslink"||conn==="rca_coax"?"digital":"analog";
      state.externalDevices.push({id,name:nm,external:true,panels:{rear:[{id:`${id}:rear:p1`,label:`${connSel.options[connSel.selectedIndex].text} · ${dir.toUpperCase()}`,connector:conn,direction:dir,protocol:proto,signal_domain:dom,status:"CAPABILITY"}]}});
      saveExternalDevices(state.externalDevices);renderAdvanced();
    });
    cancelBtn.addEventListener("click",()=>form.remove());
    form.append(nameIn,dirSel,connSel,saveBtn,cancelBtn);bar.append(form);
  });
  board.append(bar);
  for(const device of allDevices()){
    const block=document.createElement("section");block.className=`physical-device-block device-${device.id}`;
    const header=document.createElement("div");header.className="physical-device-heading";
    const name=document.createElement("h3");name.textContent=device.name;
    const kind=document.createElement("span");kind.textContent=device.external?"DISPOSITIVO ESTERNO":(device.system?"SCHEDA RILEVATA (SISTEMA)":(device.id==="topping-e30"?"DAC · AK4493":"INTERFACCIA AUDIO"));
    header.append(name,kind);
    if(device.external){
      const addPortBtn=document.createElement("button");addPortBtn.type="button";addPortBtn.className="btn";addPortBtn.textContent="+ Porta";addPortBtn.style.marginLeft="auto";
      addPortBtn.addEventListener("click",()=>{
        if(block.querySelector(".ext-port-form"))return;
        const pf=document.createElement("div");pf.className="ext-port-form";pf.style.cssText="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0;";
        const dSel=document.createElement("select");dSel.add(new Option("Uscita (OUT)","out"));dSel.add(new Option("Ingresso (IN)","in"));
        const cSel=document.createElement("select");
        for(const [v,t] of [["rca_pair","RCA L/R"],["toslink","Optical TOSLINK"],["rca_coax","Coax S/PDIF"],["xlr_pair","XLR Bilanciato"],["hdmi","HDMI Audio"]])cSel.add(new Option(t,v));
        const ok=document.createElement("button");ok.type="button";ok.className="btn";ok.textContent="Aggiungi porta";
        const no=document.createElement("button");no.type="button";no.className="btn";no.textContent="Annulla";
        ok.addEventListener("click",()=>{
          const dir=dSel.value,conn=cSel.value;
          const proto=conn==="toslink"||conn==="rca_coax"||conn==="hdmi"?"spdif":"analog_line";
          const dom=conn==="toslink"||conn==="rca_coax"||conn==="hdmi"?"digital":"analog";
          const pid=`${device.id}:rear:p${device.panels.rear.length+1}`;
          device.panels.rear.push({id:pid,label:`${cSel.options[cSel.selectedIndex].text} · ${dir.toUpperCase()}`,connector:conn,direction:dir,protocol:proto,signal_domain:dom,status:"CAPABILITY"});
          saveExternalDevices(state.externalDevices);renderAdvanced();
        });
        no.addEventListener("click",()=>pf.remove());
        pf.append(dSel,cSel,ok,no);block.insertBefore(pf,block.children[1]);
      });
      const del=document.createElement("button");del.type="button";del.className="btn";del.textContent="Rimuovi";
      del.addEventListener("click",()=>{state.externalDevices=state.externalDevices.filter(d=>d.id!==device.id);saveExternalDevices(state.externalDevices);renderAdvanced();});
      header.append(addPortBtn,del);
    }
    block.append(header);
    for(const [panel,ports] of Object.entries(device.panels))block.append(createPanel(device,panel,ports));
    board.append(block);
  }
  renderCables();
}
function cableColor(src){return src.connector==="toslink"?"#42b8e8":src.connector==="rca_coax"?"#e3bd42":"#5dc58d";}
function renderCables(){
  const board=byId("physical-device-board");if(!board)return;
  let layer=board.querySelector(".physical-cable-layer");if(layer)layer.remove();
  const rect=board.getBoundingClientRect();if(!rect.width||!rect.height)return;
  layer=svgEl("svg",{class:"physical-cable-layer",viewBox:`0 0 ${rect.width} ${rect.height}`,preserveAspectRatio:"none","aria-label":"Collegamenti audio"});
  layer.style.width=`${rect.width}px`;layer.style.height=`${rect.height}px`;
  const drawCable=(c,{index=-1,pending=false}={})=>{
    const a=board.querySelector(`[data-port-id="${CSS.escape(c.source_port_id)}"]`),b=board.querySelector(`[data-port-id="${CSS.escape(c.destination_port_id)}"]`);
    if(!a||!b)return;
    const ar=a.getBoundingClientRect(),br=b.getBoundingClientRect();
    const x1=ar.left+ar.width/2-rect.left,y1=ar.top+ar.height/2-rect.top,x2=br.left+br.width/2-rect.left,y2=br.top+br.height/2-rect.top;
    const mid=(x1+x2)/2, startX=x1+Math.sign(mid-x1)*19, endX=x2+Math.sign(mid-x2)*19;
    const cableStroke=pending?"#e6ad45":cableColor(getPort(c.source_port_id));
    const d=`M ${startX} ${y1} H ${mid} V ${y2} H ${endX}`;
    const path=svgEl("path",{d,fill:"none",stroke:cableStroke,"stroke-width":pending?4:5,"stroke-linecap":"round","stroke-linejoin":"round",class:pending?"physical-cable physical-cable-pending":"physical-cable"});
    if(pending){path.setAttribute("stroke-dasharray","9 8");path.setAttribute("aria-label","Anteprima non salvata");}
    else{
      path.style.pointerEvents="stroke";path.dataset.connectionIndex=index;path.setAttribute("tabindex","0");path.setAttribute("role","button");path.setAttribute("aria-label","Rimuovi collegamento");
      path.addEventListener("click",()=>removeConnection(index));path.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();removeConnection(index);}});
    }
    const glow=svgEl("path",{d,fill:"none",stroke:"#000","stroke-opacity":".35","stroke-width":11,"stroke-linecap":"round","stroke-linejoin":"round"});
    layer.append(glow,path);
    for(const [cx,cy] of [[startX,y1],[endX,y2]])layer.append(svgEl("circle",{cx,cy,r:4,fill:cableStroke,stroke:"#e8f2f7","stroke-width":1,"pointer-events":"none"}));
  };
  state.connections.forEach((c,i)=>drawCable(c,{index:i}));
  if(state.pendingConnection&&!state.connections.some(c=>c.source_port_id===state.pendingConnection.source_port_id&&c.destination_port_id===state.pendingConnection.destination_port_id))drawCable(state.pendingConnection,{pending:true});
  board.prepend(layer);
}
async function persistConnections(){
  const data=await api("/api/v1/physical-patchbay/connections",{connections:state.connections});
  state.connections=data.connections||[];state.pendingConnection=null;state.pendingValidation=null;
  syncSimpleFromGraph();
  byId("physical-source").value=state.selectedOut;byId("physical-destination").value=state.selectedIn;
  updateSimpleSummary();renderCables();return data;
}
async function addConnection(source,destination){
  try{
    if(source.startsWith("ext-")||destination.startsWith("ext-")||source.startsWith("sys-")||destination.startsWith("sys-")){
      const sp=getPort(source),dp=getPort(destination);
      if(!sp||!dp||sp.connector!==dp.connector){
        setResult({status:"INCOMPATIBLE",compatible:false,reason:`Connettori incompatibili: ${sp?.connector||source} → ${dp?.connector||destination}`});
        return;
      }
      const next=state.connections.filter(c=>c.destination_port_id!==destination&&c.source_port_id!==source);
      next.push({source_port_id:source,destination_port_id:destination});
      state.connections=next;state.selectedOut=source;state.selectedIn=destination;
      renderAdvanced();
      setResult({status:"COMPATIBLE",compatible:true,reason:"Collegamento esterno aggiunto alla vista grafica."});
      return;
    }
    const check=await api("/api/v1/physical-patchbay/validate",{source_port_id:source,destination_port_id:destination});setResult(check);
    if(!check.compatible)return;
    const previous=state.connections.slice();
    const next=state.connections.filter(c=>c.destination_port_id!==destination&&c.source_port_id!==source);
    next.push({source_port_id:source,destination_port_id:destination});
    state.connections=next;state.selectedOut=source;state.selectedIn=destination;
    try{await persistConnections();}catch(error){state.connections=previous;renderCables();throw error;}
    setResult({...check,reason:"Collegamento compatibile salvato. La linea è una rappresentazione del cablaggio fisico, non attiva il routing hardware."});
  }catch(e){result.className="notice danger";result.textContent=`Salvataggio non riuscito: ${e.message}`;}
}
async function removeConnection(index){
  const old=state.connections;state.connections=old.filter((_,i)=>i!==index);
  try{await persistConnections();result.className="notice info";result.textContent="Collegamento rimosso e configurazione aggiornata.";}
  catch(e){state.connections=old;renderCables();result.className="notice danger";result.textContent=`Rimozione non riuscita: ${e.message}`;}
}
async function clearConnections(){
  if(!state.connections.length)return;
  const old=state.connections;state.connections=[];
  try{await persistConnections();result.className="notice info";result.textContent="Tutti i collegamenti sono stati rimossi.";}
  catch(e){state.connections=old;renderCables();result.className="notice danger";result.textContent=e.message;}
}
async function checkSimple(){
  updatePendingFromSimple();
  if(!state.pendingConnection){result.className="notice danger";result.textContent="Seleziona una sorgente OUT e una destinazione IN.";return;}
  try{
    const check=await api("/api/v1/physical-patchbay/validate",state.pendingConnection);
    state.pendingValidation=check;setResult(check);
    if(!check.compatible){renderCables();return;}
    await addConnection(state.pendingConnection.source_port_id,state.pendingConnection.destination_port_id);
    result.className="notice info";
    result.textContent="Collegamento compatibile salvato. La Patch Bay avanzata mostra ora lo stesso cavo continuo.";
  }catch(e){result.className="notice danger";result.textContent=`Conferma non riuscita: ${e.message}`;}
}
function setMode(mode){
  const simple=mode==="simple";byId("physical-simple").hidden=!simple;byId("physical-advanced").hidden=simple;
  byId("physical-mode-simple").classList.toggle("primary",simple);byId("physical-mode-advanced").classList.toggle("primary",!simple);
  byId("physical-mode-simple").setAttribute("aria-pressed",String(simple));byId("physical-mode-advanced").setAttribute("aria-pressed",String(!simple));
  if(!simple){renderAdvanced();requestAnimationFrame(renderCables);}
}

// Real ALSA Virtual Rack: separate from the illustrative physical-cable view.
const rackState={devices:null,staged:false};
const rackStatus=byId("rack-status");
function rackMessage(message,kind="info"){rackStatus.className=`notice ${kind}`;rackStatus.textContent=message;}
function rackEndpointRows(direction){
  const model=globalThis.ChronauraEndpoints;
  if(model&&model.state.inventory){return model.normalize(direction,{includeSimulated:false}).map(x=>({value:x.id,label:x.label,card:x.card,ep:x.ep}));}
  const rows=[];
  for(const card of (rackState.devices?.cards||[])) for(const ep of (card.endpoints||[])){
    if(!(ep.directions||[]).includes(direction)||ep.selectable===false||String(ep.id||"").startsWith("sim:"))continue;
    rows.push({value:ep.id,label:`${card.name||card.id} · ${ep.id} · ${direction.toUpperCase()}`,card,ep});
  }
  return rows;
}
function fillRackSelect(id,direction,configured){
  const select=byId(id),rows=rackEndpointRows(direction),previous=select.value;
  const model=globalThis.ChronauraEndpoints;
  const shared=model?model.selection(direction):'';
  select.replaceChildren();const blank=document.createElement("option");blank.value="";blank.textContent="Seleziona endpoint reale…";select.append(blank);
  for(const row of rows){const opt=document.createElement("option");opt.value=row.value;opt.textContent=row.label;select.append(opt);}
  const preferred=shared||previous||configured||"";if([...select.options].some(o=>o.value===preferred))select.value=preferred;
  updateRackInfo(direction);
}
function updateRackInfo(direction){
  const id=direction==="capture"?"rack-capture":"rack-playback",info=byId(id+"-info"),selected=byId(id).value;
  const row=rackEndpointRows(direction).find(x=>x.value===selected);
  if(!row){info.textContent="Nessun endpoint selezionato.";return;}
  const e=row.ep,c=row.card;
  const facts=[c.driver||"ALSA",`Card ${c.index} · ${c.id}`,`PCM ${e.device_index}`,`Direzione ${(e.directions||[]).join(" / ")}`];
  if(e.description)facts.push(e.description);
  facts.push("Rate/formati/canali: da verificare con apertura e negoziazione ALSA");
  info.textContent=facts.join(" · ");
}
function renderRackBoard(){
  const board=byId("rack-ports-board");if(!board)return;board.replaceChildren();
  for(const [direction,title] of [["capture","INGRESSI · CAPTURE"],["playback","USCITE · PLAYBACK"]]){
    const lane=document.createElement("section");lane.className="rack-lane";const heading=document.createElement("h4");heading.textContent=title;lane.append(heading);
    const rows=rackEndpointRows(direction);
    if(!rows.length){const empty=document.createElement("p");empty.className="mutedline";empty.textContent="Nessun endpoint reale disponibile.";lane.append(empty);}
    for(const row of rows){
      const tile=document.createElement("article");tile.className="rack-endpoint";tile.draggable=true;tile.dataset.endpoint=row.value;tile.dataset.direction=direction;
      const name=document.createElement("b");name.textContent=row.card.name||row.card.id;
      const endpoint=document.createElement("code");endpoint.textContent=row.value;
      const detail=document.createElement("small");detail.textContent=`${row.card.driver||"ALSA"} · PCM ${row.ep.device_index} · ${(row.ep.directions||[]).join(" / ")} · ${row.ep.description||""}`;
      tile.append(name,endpoint,detail);
      tile.addEventListener("click",()=>{byId(direction==="capture"?"rack-capture":"rack-playback").value=row.value;globalThis.ChronauraEndpoints?.setSelection(direction,row.value);invalidateRackStage(direction);updateRackInfo(direction);});
      tile.addEventListener("dragstart",e=>{e.dataTransfer.setData("application/x-chronaura-endpoint",JSON.stringify({id:row.value,direction}));e.dataTransfer.effectAllowed="link";});
      if(direction==="playback"){
        tile.addEventListener("dragover",e=>{e.preventDefault();tile.classList.add("drop-target");});
        tile.addEventListener("dragleave",()=>tile.classList.remove("drop-target"));
        tile.addEventListener("drop",async e=>{
          e.preventDefault();tile.classList.remove("drop-target");
          try{const src=JSON.parse(e.dataTransfer.getData("application/x-chronaura-endpoint")||"{}");if(src.direction!=="capture")throw new Error("Trascina una porta Capture su una porta Playback.");byId("rack-capture").value=src.id;byId("rack-playback").value=row.value;globalThis.ChronauraEndpoints?.setSelection("capture",src.id);globalThis.ChronauraEndpoints?.setSelection("playback",row.value);updateRackInfo("capture");updateRackInfo("playback");await stageRack();}
          catch(err){rackMessage(err.message,"danger");}
        });
      }
      lane.append(tile);
    }
    board.append(lane);
  }
}
async function refreshRack(sharedInventory){
  try{
    const devices=sharedInventory||await api("/api/v1/devices");
    rackState.devices=devices;
    renderAdvanced();
    if(globalThis.ChronauraEndpoints)globalThis.ChronauraEndpoints.setInventory(devices);
    const configured=devices.configured||{};
    const cards=devices.cards||[];
    const current=(direction)=>{
      const match=configured[direction+"_match"],dev=String(configured[direction+"_dev"]??0);
      for(const c of cards)if(c.id===match||c.name===match)for(const ep of(c.endpoints||[]))if(String(ep.device_index)===dev&&(ep.directions||[]).includes(direction))return ep.id;
      return "";
    };
    const capConfigured=current("capture"),playConfigured=current("playback");
    if(globalThis.ChronauraEndpoints){globalThis.ChronauraEndpoints.setConfigured("capture",capConfigured);globalThis.ChronauraEndpoints.setConfigured("playback",playConfigured);}
    fillRackSelect("rack-capture","capture",capConfigured);
    fillRackSelect("rack-playback","playback",playConfigured);
    renderRackBoard();
    const isSim=devices.simulation===true;
    const runtime=devices.runtime||{};
    const capOpen=runtime.capture_open===true&&runtime.capture_device===byId("rack-capture").value;
    const playOpen=runtime.playback_open===true&&runtime.playback_device===byId("rack-playback").value;
    if(capOpen&&playOpen)byId("rack-route-summary").textContent=`ACTIVE · ${runtime.capture_device} → ChronAura DSP → ${runtime.playback_device}`;
    else if(byId("rack-capture").value&&byId("rack-playback").value)byId("rack-route-summary").textContent=`CONFIGURATO · ${byId("rack-capture").value} → ChronAura DSP → ${byId("rack-playback").value} · non dichiarato ACTIVE finché il motore non apre entrambi i PCM`;
    byId("rack-stage").disabled=isSim;
    byId("rack-apply").disabled=isSim;
    const source=sharedInventory?"Snapshot condiviso Studio":"Aggiornamento richiesto";
    rackMessage(`${source} · ${cards.length} schede rilevate · inventario ${devices.scan_mode||"non specificato"}. ${devices.note||""}${isSim?" Sandbox attivo: routing hardware disabilitato.":" Endpoint reali disponibili."}` ,isSim?"danger":"info");
  }catch(e){rackMessage(`Inventario periferiche non disponibile: ${e.message}`,"danger");}
}
async function stageRack(){
  const capture=byId("rack-capture").value,playback=byId("rack-playback").value;
  if(!capture||!playback){rackMessage("Seleziona un ingresso Capture e un'uscita Playback.","danger");return;}
  try{
    const result=await api("/api/v1/config/staged",{capture_endpoint:capture,playback_endpoint:playback},"PUT");
    rackState.staged=true;byId("rack-apply").disabled=false;
    if(globalThis.ChronauraEndpoints){globalThis.ChronauraEndpoints.clearDirty("capture");globalThis.ChronauraEndpoints.clearDirty("playback");}
    byId("rack-route-summary").textContent=`ROUTE STAGED · ${capture} → ChronAura DSP → ${playback}`;
    rackMessage(`Collegamento software validato e salvato in staged. ${result.note||"Il motore non è ancora stato modificato."} Premi «Seleziona e Applica» per aprire e negoziare i due endpoint.`,"info");
  }catch(e){rackState.staged=false;rackMessage(`Validazione/staging rifiutati: ${e.message}`,"danger");}
}
async function applyRack(){
  const capture=byId("rack-capture").value,playback=byId("rack-playback").value;
  if(!capture||!playback){rackMessage("Seleziona un ingresso Capture e un'uscita Playback.","danger");return;}
  if(globalThis.ChronauraApplyConfig){
    if(!confirm("Applicare il routing ALSA? Il motore audio verrà riavviato e il flusso corrente interrotto."))return;
    const result=await globalThis.ChronauraApplyConfig.applyConfigImmediately({capture_endpoint:capture,playback_endpoint:playback},{messages:["rack-status","staged-msg"],startIfStopped:true,onStaged:()=>{rackState.staged=true;}});
    if(result.ok===false&&result.reason!=="safety-blocked")rackMessage("Applicazione o riavvio non riuscito. Verifica configurazione e Safety Interlock; non considerare attiva la nuova route finché Engine non conferma l’apertura ALSA.","danger");
    setTimeout(()=>refreshRack(),1800);
    return;
  }
  if(!rackState.staged){rackMessage("Prima valida e salva il collegamento.","danger");return;}
  if(!confirm("Applicare il routing ALSA? Il motore audio verrà riavviato e il flusso corrente interrotto."))return;
  byId("rack-apply").disabled=true;
  try{
    await api("/api/v1/engine/stop",{},"POST");
    const committed=await api("/api/v1/config/apply",{},"POST");
    const started=await api("/api/v1/engine/start",{},"POST");
    rackMessage(`Configurazione applicata e richiesta di avvio Engine inviata. ${committed.stdout||""} ${started.stdout||""} Lo screening CPU deve risultare superato nel pannello Hardware Advisor; il risultato non certifica XRUN o stabilità prolungata. Controlla apertura Capture/Playback e parametri ALSA negoziati.`,"info");
    setTimeout(()=>refreshRack(),1800);
  }
  catch(e){rackMessage(`Applicazione o riavvio non riuscito: ${e.message}. Verifica configurazione e Safety Interlock; non considerare attiva la nuova route finché Engine non conferma l’apertura ALSA.`,"danger");byId("rack-apply").disabled=false;}
}
byId("rack-refresh").addEventListener("click",refreshRack);
byId("rack-stage").addEventListener("click",stageRack);
byId("rack-apply").addEventListener("click",applyRack);
function invalidateRackStage(direction){
  if(!rackState.staged)return;
  rackState.staged=false;
  byId("rack-route-summary").textContent="SELEZIONE MODIFICATA · usa «Seleziona e Applica» per applicare la nuova route";
  rackMessage(`Selezione ${direction === 'capture' ? 'Capture' : 'Playback'} modificata. Il precedente staging non è più applicabile; applica o salva di nuovo la nuova route.`,"info");
}
byId("rack-capture").addEventListener("change",()=>{const m=globalThis.ChronauraEndpoints;if(m)m.setSelection("capture",byId("rack-capture").value);invalidateRackStage("capture");updateRackInfo("capture");});
byId("rack-playback").addEventListener("change",()=>{const m=globalThis.ChronauraEndpoints;if(m)m.setSelection("playback",byId("rack-playback").value);invalidateRackStage("playback");updateRackInfo("playback");});
globalThis.ChronauraEndpoints?.subscribe(()=>{
  const m=globalThis.ChronauraEndpoints;if(!m)return;
  for(const [id,direction] of [["rack-capture","capture"],["rack-playback","playback"]]){
    const sel=byId(id),shared=m.selection(direction);
    if(shared&&shared!==sel.value&&[...sel.options].some(o=>o.value===shared)){
      sel.value=shared;invalidateRackStage(direction);updateRackInfo(direction);
    }
  }
});
// Studio owns the periodic /devices request. Consume that exact snapshot so Rack
// inventory and ALSA Routing cannot present different enumerations in one cycle.
// The manual button above remains an explicit read-only recovery refresh.
globalThis.ChronauraRack={consumeInventory:inventory=>refreshRack(inventory)};

globalThis.ChronauraPhysicalPatchbay={setMode,renderAdvanced};
if(document.body.classList.contains("advanced-mode"))setMode("advanced");
byId("physical-mode-simple").addEventListener("click",()=>setMode("simple"));
byId("physical-mode-advanced").addEventListener("click",()=>setMode("advanced"));
byId("physical-check").addEventListener("click",checkSimple);
byId("physical-source").addEventListener("change",updatePendingFromSimple);
byId("physical-destination").addEventListener("change",updatePendingFromSimple);
byId("physical-clear").addEventListener("click",clearConnections);
window.addEventListener("resize",()=>requestAnimationFrame(renderCables));
if("ResizeObserver" in window)new ResizeObserver(()=>renderCables()).observe(byId("physical-device-board"));
(async()=>{
  try{
    const [ports,connections]=await Promise.all([api("/api/v1/physical-patchbay/ports"),api("/api/v1/physical-patchbay/connections")]);
    state.ports=ports.devices||[];state.connections=connections.connections||[];
    state.pendingConnection=null;syncSimpleFromGraph();
    renderSimple();renderAdvanced();await refreshRack();
    result.className="notice info";
    result.textContent=`Registro caricato · ${allPorts().length} porte audio fisiche · ${state.connections.length} collegamenti ripristinati. USB e alimentazione escluse.`;
  }catch(e){result.className="notice danger";result.textContent=`Patchbay non disponibile: ${e.message}`;}
})();

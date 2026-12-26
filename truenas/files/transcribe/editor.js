"use strict";
const el = id => document.getElementById(id);
const audio = el("audio");
let job = "", data = {rows: [], names: []}, selected = "", saving = false, version = 0;
let stopAt = null, passageDirty = false, draftDirty = false, lastResponse = "";
function library(open) {
  el("sidebar").classList.toggle("open", open);
  el("libraryToggle").setAttribute("aria-expanded", String(open));
}
el("libraryToggle").onclick = () => library(!el("sidebar").classList.contains("open"));
function playRange(start, end = null) {
  stopAt = end;
  audio.currentTime = start;
  audio.play().catch(report);
}
function rememberSection() {
  try { sessionStorage.setItem("section-"+job, String(slot)); } catch {}
}
audio.addEventListener("timeupdate",()=>{if(stopAt!==null && audio.currentTime>=stopAt){audio.pause();stopAt=null;}});
let mode = "edit", cloud = {rows:[]}, slot = 0, dirty = false, choice = "Merged", uploading = false;
function node(tag, text, cls) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function button(text, click, cls) {
  const b = node("button", text, cls); b.onclick = click; return b;
}
function stamp(seconds) { return new Date(Math.floor(seconds) * 1000).toISOString().slice(11,19); }
async function api(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok && url.startsWith("/upload") && r.headers.get("content-type")?.includes("application/json")) throw Error((await r.json()).error);
  if (!r.ok) throw Error(r.status === 409 ? "Another tab saved this passage. Cancel and reopen it to load the latest version." : "Request failed (" + r.status + ").");
  return r.json();
}
function report(err) { el("message").textContent = err.message; }
function setSaving(active) {
  saving = active;
  el("rows").inert = el("comparison").inert = active;
}
function leave() { return !saving && (!(passageDirty || dirty) || confirm("Discard the open edit?")); }
async function openJob(id) {
  if (id === job) {library(false);return;}
  if (!leave()) return;
  library(false); lastResponse=""; passageDirty=false; draftDirty=false; stopAt=null; job = id; selected = ""; dirty=false; mode="edit"; slot=0; version++; location.hash = id;
  try { slot = Math.max(0, parseInt(sessionStorage.getItem("section-"+id),10) || 0); } catch {}
  el("resume").hidden=true; el("resume").disabled=false;
  el("addSpeaker").hidden=true; el("newSpeaker").value=""; showNames([]);
  el("tabs").hidden=true; el("summaryPanel").hidden=true; el("comparison").hidden=true;
  audio.src = "/jobs/" + id + "/audio"; data = {rows: [], names: []}; el("rows").replaceChildren();
  document.querySelectorAll(".record").forEach(b => b.setAttribute("aria-current", String(b.value === job)));
  el("title").textContent = document.querySelector(".record[aria-current=true]").textContent;
  el("message").textContent = ""; el("search").value = ""; el("only").checked = false;
  await refresh();
}
function transcriptionProgress(status, duration) {
  if (/fail|incomplete/i.test(status)) return status;
  if (/^(done$|transcript ready)/i.test(status)) return "100%";
  const part = status.match(/^(?:OpenAI comparison: )?part (\d+)(?:\/| of )(\d+)/i);
  if (part) {
    const current = Number(part[1]), total = Number(part[2]);
    if (current < 1 || current > total) return status;
    // Each completed part covers five minutes, except the final, shorter part.
    const seconds = Math.ceil(duration / 300) === total ? duration : total * 300;
    return Math.min(99, Math.round(100 * (current - 1) * 300 / seconds)) + "%";
  }
  if (/isolated voice/i.test(status)) return "99%";
  if (/^(queued|decoding|local speech|identifying speakers|transcribing from minute)/i.test(status)) return "0%";
  return status;
}
async function refresh(force = false) {
  if (!job || selected || dirty) return;
  const epoch = ++version;
  const next = await api("/jobs/" + job);
  const other = next.companion ? await api("/jobs/" + next.companion) : {rows:[]};
  if (epoch !== version || selected || dirty) return;
  const response = JSON.stringify([next,other]);
  if (!force && response === lastResponse) return;
  lastResponse = response;
  cloud=other;
  data = next;
  const localProgress = transcriptionProgress(next.status, audio.duration);
  el("status").textContent = next.companion
    ? "Local: "+localProgress+" · OpenAI: "+transcriptionProgress(other.status, audio.duration)
    : "Transcription: "+localProgress+" · "+next.rows.length+" passages";
  el("resume").hidden=!(next.paused || other.paused);
  if (next.analyzing) el("status").textContent += " · Comparing voices…";
  el("tabs").hidden=false; el("compareTab").hidden=!next.companion;
  el("addSpeaker").hidden=false;
  showNames(next.names);
  const offsets = [el("left").scrollTop, el("right").scrollTop];
  el("export").disabled = !next.rows.length && !other.rows.length; drawMode();
  if (mode === "compare") {el("left").scrollTop=offsets[0];el("right").scrollTop=offsets[1];}
}
el("resume").onclick=async()=>{
  const id=job, resume=el("resume");
  resume.disabled=true;
  try {
    await api("/jobs/"+id+"/resume",{method:"POST"});
    if(job===id) el("message").textContent="Resume requested. Completed sections are saved.";
  } catch(err){if(job===id) report(err);}
  finally{if(job===id) resume.disabled=false;}
};
function showNames(names) {
  el("names").replaceChildren(...names.map(n => node("span", n, "tag")));
  el("people").replaceChildren(...names.map(n => {const o = node("option"); o.value = n; return o;}));
}
el("addSpeaker").onsubmit=async event=>{
  event.preventDefault();
  const id=job, input=el("newSpeaker"), name=input.value.trim();
  if(!id || !name){input.focus();return;}
  try {
    const saved=await api("/jobs/"+id+"/speakers",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name})});
    if(job!==id) return;
    version++;
    data.names=[...new Set([...data.names,saved.name])].sort();
    showNames(data.names);
    if(input.value.trim()===name) input.value="";
    input.focus();
  } catch(err){if(job===id) report(err);}
};
function render() {
  const box = el("rows"), fragment = document.createDocumentFragment(), query = el("search").value.trim().toLowerCase();
  for (const row of data.rows) {
    if (row.id !== selected && ((el("only").checked && !row.suggestion) || ![row.text,row.speaker,row.name,row.suggestion].join(" ").toLowerCase().includes(query))) continue;
    const line = node("div", undefined, "row"); fragment.append(line);
    const time = button(stamp(row.start), () => playRange(row.start), "time");
    time.title = "Play from " + stamp(row.start); line.append(time);
    if (row.id !== selected) {
      const action = button("", () => { if (leave()) {selected=row.id; passageDirty=false; render(); el("speaker").focus({preventScroll:true});} }, "line");
      action.append(node("strong", row.name || row.speaker), node("span",row.text.trim()));
      if (row.suggestion) action.append(document.createElement("br"),node("small","Suggested: "+row.suggestion,"suggest"));
      line.append(action); continue;
    }
    const form=node("div",undefined,"form"), name=node("input"), text=node("textarea");
    name.id="speaker"; name.value=row.name; name.maxLength=100; name.setAttribute("list","people"); name.placeholder=row.speaker;
    text.value=row.text; text.rows=3; text.maxLength=16000;
    const a=node("label","Speaker"), b=node("label","Transcript"); a.append(name); b.append(text);
    const actions=node("div",undefined,"actions"); form.append(a,b,actions);
    name.oninput = text.oninput = () => {passageDirty=true;};
    actions.append(button("Replay passage",()=>playRange(row.start,row.end))); line.append(form);
    if (row.suggestion) actions.append(button("Use "+row.suggestion,()=>{name.value=row.suggestion;passageDirty=true;}));
    actions.append(button("Save", async () => {
      if (saving) return; setSaving(true);
      try {
        await api("/jobs/"+job+"/"+row.id,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:text.value,name:name.value,rev:row.rev})});
        selected=""; passageDirty=false; el("message").textContent="Passage saved"; await refresh(true);
      } catch(err) {report(err);} finally {setSaving(false);}
    },"primary"),button("Cancel",()=>{if(!saving){selected=""; passageDirty=false; refresh(true).catch(report);}}));
  }
  if (!fragment.childNodes.length) fragment.append(node("p",data.rows.length ? "No matching passages." : "Passages will appear here as transcription completes.","meta"));
  box.replaceChildren(fragment);
}
function lineText(row) {return "["+stamp(row.start)+"] "+(row.name||row.speaker)+": "+row.text.trim();}
function inSection(rows, n) {return rows.filter(r=>Math.floor(r.start/30)===n);}
function sectionCount() {
  return Math.max(1,...data.rows.concat(cloud.rows).map(r=>Math.floor(r.start/30)+1),...Object.keys(data.sections||{}).map(n=>Number(n)+1));
}
function sectionText(rows){return rows.map(lineText).join("\n");}
function drawMode(){
  el("comparison").hidden=mode !== "compare";
  el("rows").hidden=el("editControls").hidden=mode !== "edit";
  el("summaryPanel").hidden=mode !== "summary";
  for (const tab of ["edit","compare","summary"]) el(tab+"Tab").setAttribute("aria-pressed",String(mode === tab));
  el("export").textContent=data.companion?"Export final transcript":"Export text";
  if(mode === "compare") drawSection();
  if(mode === "edit") render();
  if(mode === "summary"){
    const summary=data.summary;
    el("generateSummary").disabled=!summary.ready || summary.pending || summary.current;
    el("generateSummary").textContent=summary.text ? "Update summary" : "Generate summary";
    let status="Send the saved transcript to OpenAI to generate a summary.";
    if(!summary.ready) status="Available when the transcript is complete.";
    if(summary.text) status=summary.current ? "AI summary with excerpts from the saved transcript." : "Update the summary for the latest text and source excerpts.";
    el("summaryStatus").textContent=summary.pending ? "Generating summary…" : summary.error || status;
    el("summaryText").textContent=summary.text;
  }
}
function changeMode(value){if(value===mode || !data.summary || !leave())return; selected="";passageDirty=false;dirty=false;draftDirty=false;mode=value;drawMode();}
for(const tab of ["edit","compare","summary"]) el(tab+"Tab").onclick=()=>changeMode(tab);
el("generateSummary").onclick=async()=>{
  const id=job;
  el("generateSummary").disabled=true;
  try {await api("/jobs/"+id+"/summary",{method:"POST"}); if(job===id) await refresh(true);}
  catch(err){if(job===id){report(err);drawMode();}}
};
function drawSection(){
  const count=sectionCount();
  slot=Math.min(slot,count-1);
  const saved=data.sections[slot];
  el("section").replaceChildren(...Array.from({length:count},(_,i)=>{const o=node("option",stamp(i*30)+" – "+stamp((i+1)*30)+(data.sections[i]?" · saved":""));o.value=i;return o;}));
  el("section").value=slot; el("prev").disabled=slot===0;el("next").disabled=slot>=count-1;
  for(const [id,rows,pick] of [["left",data.rows,"pickLocal"],["right",cloud.rows,"pickCloud"]]){
    const group=inSection(rows,slot), box=el(id);box.replaceChildren();
    for(const row of group){
      const l=node("label",undefined,"choice"),c=node("input");c.type="checkbox";c.value=row.id;
      const item=node("div",undefined,"sourceRow");
      const play=button(stamp(row.start),()=>playRange(row.start,row.end),"time");
      play.setAttribute("aria-label","Play "+(row.name||row.speaker)+" at "+stamp(row.start));
      const words=node("span");words.append(node("strong",row.name||row.speaker),node("span",row.text.trim()));
      c.onchange=updateChecks;l.append(c,words);item.append(play,l);box.append(item);
    }
    if(!group.length)box.append(node("small","No passages available here."));
    el(pick).disabled=!group.length;
  }
  choice=saved?.source||"Local"; el("draft").value=saved?saved.text:sectionText(inSection(data.rows,slot));
  el("draftLabel").textContent=saved?"Saved selection · "+saved.source:"Local draft";
  draftDirty=false;updateChecks();el("saveSection").disabled=true;
}
function updateChecks(){
  const count=el("comparison").querySelectorAll(".choice input:checked").length;
  dirty=draftDirty || count>0;
  el("combine").disabled=!count;
  el("combine").textContent=count?"Combine "+count+" selected":"Combine checked passages";
  el("discard").disabled=!dirty;
}
el("atAudio").onclick=()=>setSlot(Math.min(sectionCount()-1,Math.floor(audio.currentTime/30)));
el("reviewDraft").onclick=()=>{el("draft").focus();};
function setSlot(n){if(!leave()){el("section").value=slot;return;}dirty=false;slot=Number(n);rememberSection();drawSection();}
el("prev").onclick=()=>setSlot(slot-1);el("next").onclick=()=>setSlot(slot+1);el("section").onchange=e=>setSlot(e.target.value);
el("listen").onclick=()=>{playRange(slot*30,(slot+1)*30);};
function mark(source){draftDirty=true;dirty=true;choice=source;el("saveSection").disabled=false;el("discard").disabled=false;el("draftLabel").textContent="Unsaved · "+source;}
el("pickLocal").onclick=()=>{el("draft").value=sectionText(inSection(data.rows,slot));mark("Local");};
el("pickCloud").onclick=()=>{el("draft").value=sectionText(inSection(cloud.rows,slot));mark("OpenAI");};
el("draft").oninput=()=>mark("Merged");
el("combine").onclick=()=>{
  const picked=[];
  for(const [id,rows] of [["left",data.rows],["right",cloud.rows]]){
    const ids=new Set([...el(id).querySelectorAll("input:checked")].map(c=>c.value));
    picked.push(...inSection(rows,slot).filter(r=>ids.has(r.id)));
  }
  if(!picked.length){el("message").textContent="Check the passages you want to combine.";return;}
  el("draft").value=sectionText(picked.sort((a,b)=>a.start-b.start));mark("Merged");
};
el("discard").onclick=()=>{dirty=false;draftDirty=false;refresh(true).catch(report);};
el("saveSection").onclick=async()=>{
  if(saving)return;setSaving(true);
  try{await api("/jobs/"+job+"/sections/"+slot,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({source:choice,text:el("draft").value,rev:data.sections[slot]?.rev||0})});
    dirty=false;draftDirty=false;el("message").textContent="Section saved";await refresh(true);
  }catch(err){report(err);}finally{setSaving(false);}
};
for (const id of ["search","only"]) el(id).oninput=()=>{if(!selected) render();};
el("export").onclick=()=>{
  if(dirty || passageDirty){el("message").textContent="Save or discard the open edit before exporting.";return;}
  const lines=data.companion ? Array.from({length:sectionCount()},(_,i)=>data.sections[i]?.text ?? sectionText(inSection(data.rows,i))).filter(Boolean) : data.rows.map(lineText);
  const link=node("a"); link.href=URL.createObjectURL(new Blob([lines.join("\n")+"\n"],{type:"text/plain"}));
  link.download=job+"-edited.txt"; link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
window.addEventListener("beforeunload",e=>{if(passageDirty||dirty||uploading){e.preventDefault();e.returnValue="";}});
async function load(){
  const list=await api("/jobs");
  el("library").replaceChildren();
  for(const item of list.filter(i=>!i.comparison || i.id===location.hash.slice(1))){
    const b=button(item.title || item.id,()=>openJob(item.id).catch(report),"record"); b.value=item.id; el("library").append(b);
  }
  const first=list.find(i=>i.id===location.hash.slice(1))||list.find(i=>!i.comparison);
  if(first) {
    await openJob(first.id);
  } else {
    library(true);
    el("uploadBox").open = true;
    el("title").textContent = "No recordings yet";
  }
}
el("upload").onsubmit=async(e)=>{
  e.preventDefault();if(uploading||!leave())return;
  const file=el("file").files[0];if(!file)return;
  if(file.size>100*1024*1024){el("uploadStatus").textContent="Choose a file under 100 MiB.";return;}
  uploading=true;el("upload").querySelector("button").disabled=true;el("uploadStatus").textContent="Uploading…";
  try{
    const receipt=await api("/upload?providers=local,openai&title="+encodeURIComponent(file.name),{method:"POST",body:file,headers:{"Content-Type":"application/octet-stream"}});
    for(let i=0;i<40;i++){
      if((await api("/jobs")).some(j=>j.id===receipt.id)){
        if(!leave()){el("uploadStatus").textContent="Upload saved. Reload after finishing your edit.";return;}
        selected="";dirty=false;passageDirty=false;location.hash=receipt.id;await load();el("compareTab").click();el("uploadStatus").textContent="";return;}
      await new Promise(resolve=>setTimeout(resolve,1000));
    }
    el("uploadStatus").textContent="Upload saved. Reload to check progress.";
  }catch(err){el("uploadStatus").textContent=err.message;}finally{uploading=false;el("upload").querySelector("button").disabled=false;}
};
load().catch(report); setInterval(()=>refresh().catch(report),10000);

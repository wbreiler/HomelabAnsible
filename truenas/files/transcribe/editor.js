"use strict";
const el = id => document.getElementById(id);
const audio = el("audio");
let job = "", data = {rows: [], names: []}, selected = "", saving = false, version = 0;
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
  if (!r.ok) throw Error(r.status === 409 ? "Another tab saved this passage. Cancel and reopen it to load the latest version." : "Request failed (" + r.status + ").");
  return r.json();
}
function report(err) { el("message").textContent = err.message; }
function leave() { return !saving && (!selected || confirm("Discard the open edit?")); }
async function openJob(id) {
  if (id === job || !leave()) return;
  job = id; selected = ""; version++; location.hash = id;
  audio.src = "/jobs/" + id + "/audio"; data = {rows: [], names: []}; el("rows").replaceChildren();
  document.querySelectorAll(".record").forEach(b => b.setAttribute("aria-current", String(b.value === job)));
  el("title").textContent = document.querySelector(".record[aria-current=true]").textContent;
  el("message").textContent = ""; el("search").value = ""; el("only").checked = false;
  await refresh();
}
async function refresh() {
  if (!job || selected) return;
  const epoch = ++version;
  const next = await api("/jobs/" + job);
  if (epoch !== version || selected) return;
  data = next;
  el("status").textContent = next.status + "  ·  " + next.rows.length + " passages" + (next.analyzing ? "  ·  Comparing voices…" : "");
  el("names").replaceChildren(...next.names.map(n => node("span", n, "tag")));
  if (!next.names.length) el("names").append(node("small","Name a speaker in a passage to start matching voices here."));
  el("people").replaceChildren(...next.names.map(n => {const o = node("option"); o.value = n; return o;}));
  el("export").disabled = !next.rows.length; render();
}
function render() {
  const box = el("rows"), fragment = document.createDocumentFragment(), query = el("search").value.trim().toLowerCase();
  for (const row of data.rows) {
    if (row.id !== selected && ((el("only").checked && !row.suggestion) || ![row.text,row.speaker,row.name,row.suggestion].join(" ").toLowerCase().includes(query))) continue;
    const line = node("div", undefined, "row"); fragment.append(line);
    const time = button(stamp(row.start), () => {audio.currentTime=row.start; audio.play().catch(report);}, "time");
    time.title = "Play from " + stamp(row.start); line.append(time);
    if (row.id !== selected) {
      const action = button("", () => { if (leave()) {selected=row.id; render(); el("speaker").focus({preventScroll:true});} }, "line");
      action.append(node("strong", row.name || row.speaker), node("span",row.text.trim()));
      if (row.suggestion) action.append(document.createElement("br"),node("small","Suggested: "+row.suggestion,"suggest"));
      line.append(action); continue;
    }
    const form=node("div",undefined,"form"), name=node("input"), text=node("textarea");
    name.id="speaker"; name.value=row.name; name.maxLength=100; name.setAttribute("list","people"); name.placeholder=row.speaker;
    text.value=row.text; text.rows=3; text.maxLength=16000;
    const a=node("label","Speaker"), b=node("label","Transcript"); a.append(name); b.append(text);
    const actions=node("div",undefined,"actions"); form.append(a,b,actions); line.append(form);
    if (row.suggestion) actions.append(button("Use "+row.suggestion,()=>{name.value=row.suggestion;}));
    actions.append(button("Save", async () => {
      if (saving) return; saving=true;
      try {
        await api("/jobs/"+job+"/"+row.id,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:text.value,name:name.value,rev:row.rev})});
        selected=""; el("message").textContent="Saved"; await refresh();
      } catch(err) {report(err);} finally {saving=false;}
    },"primary"),button("Cancel",()=>{if(!saving){selected=""; refresh().catch(report);}}));
  }
  if (!fragment.childNodes.length) fragment.append(node("p",data.rows.length ? "No matching passages." : "Passages will appear here as transcription completes.","meta"));
  box.replaceChildren(fragment);
}
for (const id of ["search","only"]) el(id).oninput=()=>{if(!selected) render();};
el("export").onclick=()=>{
  const lines=data.rows.map(r=>"["+stamp(r.start)+"] "+(r.name||r.speaker)+": "+r.text.trim());
  const link=node("a"); link.href=URL.createObjectURL(new Blob([lines.join("\n")+"\n"],{type:"text/plain"}));
  link.download=job+"-edited.txt"; link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
window.addEventListener("beforeunload",e=>{if(selected){e.preventDefault();e.returnValue="";}});
async function load(){
  const list=await api("/jobs");
  for(const item of list){
    const b=button(item.title || item.id,()=>openJob(item.id).catch(report),"record"); b.value=item.id; el("library").append(b);
  }
  const first=list.find(i=>i.id===location.hash.slice(1))||list[0];
  if(first) await openJob(first.id);
}
load().catch(report); setInterval(()=>refresh().catch(report),10000);

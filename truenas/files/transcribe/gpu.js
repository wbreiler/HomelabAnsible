"use strict";
const el = id => document.getElementById(id);
function metric(value, unit, digits=0) {
  return Number.isFinite(value) ? value.toFixed(digits) + unit : "—";
}
let historySamples=[], endTime=0, inspected=null, displayedTime=null;
const cursor=el("cursor");
function draw() {
  const canvas=el("trend"), ctx=canvas.getContext("2d");
  const w=canvas.clientWidth, h=canvas.clientHeight, ratio=window.devicePixelRatio || 1;
  if(!w || !h) return;
  canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
  ctx.scale(ratio,ratio);
  const x=t=>(1-(endTime-t)/300)*w, y=v=>2+(100-v)*(h-4)/100;
  ctx.strokeStyle="#c7d5d4";
  for(const value of [0,50,100]){ctx.beginPath();ctx.moveTo(0,y(value));ctx.lineTo(w,y(value));ctx.stroke();}
  const samples=historySamples.filter(([t])=>t>=endTime-300);
  let last=0;
  ctx.strokeStyle="#125a56";ctx.lineWidth=2;ctx.beginPath();
  for(const [t,usage] of samples){
    if(!Number.isFinite(usage)){last=0;continue;}
    if(t-last>10)ctx.moveTo(x(t),y(usage));else ctx.lineTo(x(t),y(usage));
    last=t;
  }
  ctx.stroke();
  const target=inspected ?? endTime;
  const point=samples.reduce((best,p)=>!best||Math.abs(p[0]-target)<Math.abs(best[0]-target)?p:best,null);
  const available=point && Math.abs(point[0]-target)<=6 && Number.isFinite(point[1]);
  displayedTime=available?point[0]:target;
  const label=endTime ? new Date((available?point[0]:target)*1000).toLocaleTimeString()+" · "+(available?point[1]+"% utilization":"No sample") : "Waiting for samples";
  el("point").textContent=label;
  cursor.setAttribute("aria-valuetext",label);
  cursor.value=Math.round(target-endTime+300);
  if(inspected!==null){
    const px=Math.max(1,Math.min(w-1,x(available?point[0]:target)));
    ctx.strokeStyle="#506965";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(px,0);ctx.lineTo(px,h);ctx.stroke();
    if(available){ctx.fillStyle="#125a56";ctx.beginPath();ctx.arc(px,y(point[1]),4,0,2*Math.PI);ctx.fill();}
  }
}
function inspect(value){inspected=endTime-300+Number(value);draw();}
cursor.oninput=()=>inspect(cursor.value);
cursor.onpointermove=e=>{
  if(e.pointerType==="mouse"){const r=cursor.getBoundingClientRect();inspect(Math.max(0,Math.min(300,300*(e.clientX-r.left)/r.width)));}
};
cursor.onpointerleave=e=>{if(e.pointerType==="mouse" && document.activeElement!==cursor){inspected=null;draw();}};
cursor.onblur=()=>{inspected=null;draw();};
cursor.onkeydown=e=>{
  if(e.key==="Escape"){inspected=null;draw();return;}
  if(["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();
    const t=displayedTime ?? endTime;
    const sample=e.key==="ArrowLeft"?historySamples.filter(p=>p[0]<t-.01).at(-1):historySamples.find(p=>p[0]>t+.01);
    if(sample){inspected=sample[0];draw();}
  }
};
new ResizeObserver(draw).observe(el("trend"));

const durations=new Map();
let whisperRows=[];
function audioLength(job){
  if(!durations.has(job)){
    const audio=new Audio();
    durations.set(job,null);
    audio.preload="metadata";
    audio.onloadedmetadata=()=>{
      durations.set(job,Number.isFinite(audio.duration)?audio.duration:null);
      audio.onloadedmetadata=null;audio.removeAttribute("src");audio.load();showWhisper();
    };
    audio.src="/jobs/"+encodeURIComponent(job)+"/audio";
  }
  return durations.get(job);
}
function showWhisper(){
  const table=el("speech");table.replaceChildren();
  for(const r of whisperRows){
    let seconds=300;
    if(r.part===r.count){
      const total=audioLength(r.job);
      seconds=total===null?null:Math.min(300,Math.max(0,total-(r.part-1)*300));
    }
    const row=table.insertRow();
    for(const v of [new Date(r.completed*1000).toLocaleString(),r.part+" / "+r.count,seconds?metric(seconds/r.seconds,"×",1):"—",metric(seconds," s",1),metric(r.seconds," s",1)]) row.insertCell().textContent=v;
  }
  el("speechEmpty").textContent=whisperRows.length?"":"Waiting for a timed Whisper section.";
}
async function poll() {
  try {
    const response=await fetch("/gpu/sample",{cache:"no-store"});
    if(!response.ok) throw Error();
    const s=await response.json(), stale=Date.now()/1000-s.time>20;
    const queue=s.queue && Date.now()/1000-s.queue.sampled<20 ? s.queue : null;
    el("owner").textContent=queue ? queue.active || "Idle" : "Unavailable";
    el("waiting").textContent=queue ? Object.entries(queue.waiting).filter(([,n])=>n>0).map(([name,n])=>name+" × "+n).join(", ") || "None" : "—";
    const card=stale ? null : s.gpu;
    const at=new Date(s.time*1000).toLocaleTimeString();
    el("status").textContent=(stale?"Collector is stale":card?"Sampled every 5 seconds":"GPU reading unavailable")+" · Last sample "+at;
    el("usage").textContent=metric(card?.usage,"%");
    el("memory").textContent=card?.total && card.used!=null ? (card.used/1024).toFixed(1)+" / "+(card.total/1024).toFixed(1)+" GiB" : "—";
    el("temp").textContent=metric(card?.temperature," °C");el("power").textContent=metric(card?.power," W");
    historySamples=s.history;endTime=Date.now()/1000;
    if(inspected!==null && inspected<endTime-300) inspected=null;
    draw();
    whisperRows=s.whisper || [];showWhisper();
    el("recent").replaceChildren();
    for(const r of s.requests || []){
      const row=el("recent").insertRow();
      for(const v of [new Date(r.completed_at).toLocaleString(),r.model.split(":")[1],metric(r.tps,"",1),r.output??"—",metric(r.first_token_ms," ms")]) row.insertCell().textContent=v;
    }
    el("empty").textContent=s.requests===null?"Magnitude timings unavailable.":s.requests.length?"":"Waiting for a completed request.";
  } catch {
    el("status").textContent="Live readings unavailable. Retrying in 5 seconds.";
    for(const id of ["usage","memory","temp","power","owner","waiting"]) el(id).textContent="—";
  } finally { setTimeout(poll,5000); }
}
poll();

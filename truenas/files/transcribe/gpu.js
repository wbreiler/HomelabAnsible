"use strict";
const el = id => document.getElementById(id);
function metric(value, unit, digits=0) {
  return Number.isFinite(value) ? value.toFixed(digits) + unit : "—";
}
function draw(samples, now) {
  const canvas=el("trend"), ctx=canvas.getContext("2d");
  ctx.clearRect(0,0,canvas.width,canvas.height);
  let last=0;
  ctx.beginPath();
  for (const [time,usage] of samples) {
    if (!Number.isFinite(usage)) {last=0; continue;}
    const x=(1-(now-time)/300)*canvas.width, y=2+(100-usage)*0.86;
    if (time-last>10) ctx.moveTo(x,y); else ctx.lineTo(x,y);
    last=time;
  }
  ctx.strokeStyle="#125a56";ctx.lineWidth=2;ctx.stroke();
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
    draw(s.history,Date.now()/1000);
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

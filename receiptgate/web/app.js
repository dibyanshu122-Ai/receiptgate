"use strict";
const $ = (id) => document.getElementById(id);
let examples = [], selected = null;
const text = (id, value) => { $(id).textContent = value == null ? "—" : String(value); };
const title = (value) => typeof value === "string" ? value.replaceAll("_"," ").replace(/^./, x=>x.toUpperCase()) : "Unavailable";
function card(snapshot) {
  const i = snapshot?.intent ?? {}, c = snapshot?.claim ?? {}, r = snapshot?.receipt, s = snapshot?.state;
  text("operation-tag", i.operation);
  text("intent-operation", i.operation);
  text("intent-target", i.target);
  text("intent-version", i.base_version);
  text("claim-status", title(c.status));
  text("claim-target", c.target);
  text("claim-id", c.action_id);
  text("receipt-status", r ? title(r.status) : "Missing");
  text("receipt-outcome", r ? `${r.outcome ?? "?"} · v${r.version ?? "?"}` : "No receipt");
  text("receipt-id", r?.receipt_id);
  text("state-outcome", s ? title(s.outcome) : "Unavailable");
  const age = (Date.parse(snapshot?.evaluated_at) - Date.parse(s?.observed_at)) / 1000;
  text("state-age", Number.isFinite(age) ? `${age}s / 300s` : "No timestamp");
  text("state-version", s?.version);
}
function clearDecision() {
  $("verdict").className = "verdict idle";
  text("verdict","WAITING");
  text("decision-summary","Run the verifier to review this evidence.");
  for(const id of ["reason-code","audit-id","baseline","check-count"]) text(id,"—");
  $("checks").replaceChildren();
}
function choose(item) {
  selected = item;
  document.querySelectorAll(".scenario").forEach(btn => {
    const active = btn.dataset.key === item.id;
    btn.classList.toggle("active",active); btn.setAttribute("aria-pressed",String(active));
  });
  text("scenario-title",item.title);
  $("json").value = JSON.stringify(item.snapshot,null,2);
  card(item.snapshot); text("dirty","");
  clearDecision();
}
function error(message) {
  $("verdict").className="verdict block";
  text("verdict","ERROR"); text("decision-summary",message);
  text("reason-code","INVALID_OR_UNAVAILABLE");text("baseline", "—");text("audit-id","—");text("check-count","—");
  $("checks").replaceChildren();
}
async function verify() {
  let snapshot;
  try { snapshot=JSON.parse($("json").value); }
  catch { error("Snapshot JSON is invalid. Edit the input and retry.");return; }
  card(snapshot);
  $("run").disabled=true;
  try {
    const response=await fetch("/api/evaluate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(snapshot)});
    const result=await response.json();
    if(!response.ok||!result.decision) throw new Error(result.error || "Local verifier unavailable");
    const d=result.decision;
    $("verdict").className="verdict "+d.verdict.toLowerCase();
    text("verdict", d.verdict === "ALLOW" ? "✓ VERIFIED" : d.verdict === "HOLD" ? "◷ HOLD" : "× BLOCKED");
    text("decision-summary", d.explanation);
    text("reason-code", d.code);text("audit-id",d.audit_id);
    text("baseline",result.baselines.lifecycle ? "WOULD ALLOW" : "WOULD NOT ALLOW");
    text("check-count", `${d.checks.filter(x=>x.passed).length}/${d.checks.length} passed`);
    $("checks").replaceChildren();
    d.checks.forEach(check => {
      const row=document.createElement("li");row.className="check-row"+(check.passed?"":" no");
      const icon=document.createElement("span");icon.className="icon";icon.textContent=check.passed?"✓":"×";
      const wrap=document.createElement("div");
      const label=document.createElement("strong");label.textContent=check.label;
      const detail=document.createElement("span");detail.className="detail";detail.textContent=check.detail;
      wrap.append(label,detail);row.append(icon,wrap); $("checks").append(row);
    });
    text("dirty","");
  } catch(err) { error(err.message); }
  finally{$("run").disabled=false;}
}
async function loadBenchmark(){
  const r=await fetch("/api/benchmark");
  const data=await r.json();
  if(!r.ok)throw new Error("Benchmark data unavailable");
  text("case-number",data.case_count);
  text("benchmark-notice",`${data.expected_allow} valid cases · ${data.expected_block} hold/block cases · false allows shown below`);
  const titles={claim:"Claim only",accepted:"Accepted or terminal",confirmed:"Confirmed only",lifecycle:"Lifecycle-only",receiptgate:"ReceiptGate"};
  $("bench-grid").replaceChildren();
  for(const [key,m] of Object.entries(data.summary)){
    const item=document.createElement("article");item.className="bench-card"+(key==="receiptgate"?" strong":"");
    const label=document.createElement("label");label.textContent=titles[key]??key;
    const value=document.createElement("b");value.textContent=`${m.fp}/${data.expected_block}`;
    const small=document.createElement("small");small.textContent=`False allows · ${m.fn} false denies`;
    const bar=document.createElement("div");bar.className="bar";
    const fill=document.createElement("span");fill.style.width=`${m.false_allow_rate*100}%`;bar.append(fill);
    item.append(label,value,small,bar);
    $("bench-grid").append(item);
  }
}
async function init(){
  try{
    const r=await fetch("/api/examples");const data=await r.json();if(!r.ok)throw new Error("Scenario data unavailable");
    examples=data.examples;
    examples.forEach((item,i)=>{
      const btn=document.createElement("button");btn.className="scenario";btn.dataset.key=item.id;
      const idx=document.createElement("span");idx.className="index";idx.textContent=String(i+1).padStart(2,"0");
      const wrap=document.createElement("div");
      const name=document.createElement("strong");name.textContent=item.title;
      const sub=document.createElement("small");sub.textContent=item.subtitle;
      wrap.append(name,sub);btn.append(idx,wrap);btn.addEventListener("click",()=>choose(item));$("examples").append(btn);
    });
    choose(examples[0]);
    await loadBenchmark();
    await verify();
  }catch(err){error(err.message);}
}
$("run").addEventListener("click",verify);
$("reset").addEventListener("click",()=>selected&&choose(selected));
$("json").addEventListener("input",()=>{text("dirty","Unsaved input · run to verify");clearDecision();});
init();

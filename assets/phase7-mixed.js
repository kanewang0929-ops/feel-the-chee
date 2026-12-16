"use strict";
(() => {
 const $=id=>document.getElementById(id), set=(id,v)=>{$(id).textContent=v;};
 const fixed=n=>Number(n).toFixed(6), signed=n=>(n>=0?"+":"")+fixed(n);
 const expectedEngine="7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5";
 function tableRow(body,values,cls=""){
   const tr=document.createElement("tr");tr.className=cls;
   for(const value of values){const td=document.createElement("td");td.textContent=String(value);tr.append(td)}
   body.append(tr);
 }
 function render(r,memory){
   if(r.schemaVersion!==2||r.experimentId!=="phase7-mixed-all100"||r.status!=="review_only"||r.automaticPromotion!==false||r.approvalRequired!==true
     ||r.completedCycles!==100||r.legacyEngineDigest!==expectedEngine
     ||!Array.isArray(r.routes)||r.routes.length!==2)throw Error("无效候选证据");
   const [j,k]=r.routes;
   if(j.agent!=="joy"||j.role!=="ensemble"||j.version!=="v3.0-quantum-ensemble"
     ||k.agent!=="kane"||k.role!=="ensemble"||k.engineDigest!==expectedEngine
     ||k.version!=="v2.0-quantum-chronological")throw Error("模型路由不一致");
   for(const route of r.routes){
    if(route.checkpointCount!==100||route.ensembleVersion!=="v3.0-quantum-ensemble"||route.baseVersion!=="v2.0-quantum-chronological"||!Array.isArray(route.weightRange)||route.weightRange.length!==2||route.weightRange[0]<.005-1e-12)throw Error("缺少全部100个检查点");
    for(const field of ["candidate","currentProduction","equalEnsemble","sampledRandom"]){
     const row=route[field];if(![row.totalHits,row.meanHits,row.meanNll].every(Number.isFinite))throw Error("缺少核验成绩");
    }
    if(![route.deltaMeanHits,route.deltaMeanNll].every(Number.isFinite))throw Error("缺少比较结果");
   }
   if(!Array.isArray(r.legacyLiveCohorts)||!r.legacyLiveCohorts.some(c=>c.engineDigest===expectedEngine))throw Error("缺少旧引擎记录");
   if(![r.fairReference.meanHits,r.fairReference.meanNll].every(Number.isFinite))throw Error("缺少理论基准");
   const last=memory?.at(-1), prior=memory?.at(-2);
   if(!Array.isArray(memory)||memory.length<2||last?.previousHash!==prior?.hash
     ||last?.report?.batchId!=="phase7-mixed-all100:"+r.batchId||last?.report?.candidateDigest!==r.candidateDigest
     ||last?.report?.traceDigest!==r.traceDigest)throw Error("缺少追加实验记忆");
   set("mixedMemory","实验记忆："+memory.length+" 条 · 原始实验保留，已追加本次混合研究");
   set("mixedStatus","已核验 "+r.completedCycles+" / 100 轮 · "+r.scoredDraws.toLocaleString("zh-CN")+" 期历史评分 · 原始评审快照");
   for(const route of r.routes){
    const n=route.agent==="joy"?"Joy":"Kane";
    set("mixed"+n,fixed(route.candidate.meanHits)+" 平均命中 · NLL "+fixed(route.candidate.meanNll)+" · 100/100 检查点");
    const rows=[
     [route.agent==="joy"?"获准 V3.0 自适应":"获准 V2.0 · 7f5b4624 + V3.0 集成",route.candidate,"candidate"],
     ["升级前 V2.0 · "+r.productionEngineDigest.slice(0,8),route.currentProduction,""],
     ["V3.0 等权集成（参考）",route.equalEnsemble,""],
     ["同随机流 · 均匀抽样",route.sampledRandom,"reference"]
    ];
    for(const [label,m,cls] of rows)
      tableRow($("mixedComparison"),[n,label,m.totalHits.toLocaleString("zh-CN"),fixed(m.meanHits),fixed(m.meanNll),signed(m.meanHits-route.currentProduction.meanHits),signed(m.meanNll-route.currentProduction.meanNll)],cls);
   }
   tableRow($("mixedComparison"),["理论","公平随机期望","—",fixed(r.fairReference.meanHits),fixed(r.fairReference.meanNll),"—","—"],"reference");
   for(const c of r.legacyLiveCohorts){
     const label=c.engineDigest.slice(0,8)+(c.engineDigest===expectedEngine?"（基础引擎旧记录）":"（现役快照）");
     tableRow($("mixedCohorts"),[label,c.scoredDraws,c.totalHits,fixed(c.meanHits),fixed(c.meanNll),c.issues.join("、")],c.engineDigest===expectedEngine?"candidate":"");
   }
 }
 const load=file=>fetch("./data/"+file,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error("研究资料不可用");return r.json();});
 Promise.all([load("quantum-v3-mixed-comparison.json"),load("quantum-v3-mixed-memory.json")])
   .then(([report,memory])=>render(report,memory))
   .catch(()=>set("mixedStatus","混合研究资料不完整或未通过核验，不得晋级。"));
})();

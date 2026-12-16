"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const set = (id, value) => { $(id).textContent = value; };
  const numeric = n => Number(n).toFixed(6);
  const percentage = n => (n * 100).toFixed(3) + "%";
  const names = {production:"V2.0 现役算法（第100轮）", ensemble:"V3.0 自适应集成", equalEnsemble:"V3.0 等权集成", random:"公平随机抽样"};
  const load = async file => {
    const response = await fetch("./data/" + file, {cache:"no-store"});
    if (!response.ok) throw Error("研究数据不可用");
    return response.json();
  };
  function render(report, memory) {
    if (report.status !== "research_only" || report.approval?.required !== true ||
        report.approval.granted !== false || report.completedCycles !== 100 ||
        report.specification?.cycles !== 100 || !Array.isArray(memory) ||
        memory.length < 1 || memory.at(-1)?.report?.batchId !== report.batchId ||
        memory.at(-1)?.report?.traceDigest !== report.traceDigest) throw Error("研究证据不完整");
    for (const name of ["joy","kane"]) {
      const w=report.final[name].weights;
      if (w.length !== 100 || w.some(x=>!Number.isFinite(x)||x<.005-1e-12)
          || Math.abs(w.reduce((a,b)=>a+b,0)-1)>1e-8) throw Error("检查点权重不完整");
      for (const role of Object.keys(names)) {
        const m=report.agents[name][role];
        if (![m.totalHits,m.meanHits,m.meanNll].every(Number.isFinite)) throw Error("缺少历史评分");
      }
    }
    set("cycles", report.completedCycles + " / 100");
    set("draws", report.archive.validDrawCount.toLocaleString("zh-CN"));
    set("archive", "截至 " + report.archive.lastDate + " · " + report.archive.lastIssue + "期");
    set("scored", report.scoredDraws.toLocaleString("zh-CN"));
    set("memory", memory.length + " 批");
    set("status", "已读取完整历史研究报告 · 批次 " + report.batchId);
    const tbody=$("comparison");
    tbody.replaceChildren();
    for(const name of ["joy","kane"]) {
      for(const [role,label] of Object.entries(names)) {
        const m=report.agents[name][role],tr=document.createElement("tr");
        if(role==="ensemble") tr.className="candidate";
        if(role==="random") tr.className="reference";
        const delta=m.meanHits-report.fairReference.meanHits;
        for(const v of [name==="joy"?"Joy":"Kane",label,m.totalHits.toLocaleString("zh-CN"),numeric(m.meanHits),numeric(m.meanNll),(delta>=0?"+":"")+numeric(delta)]) {
          const td=document.createElement("td");td.textContent=v;tr.append(td);
        }
        tbody.append(tr);
      }
      const w=report.final[name].weights;
      set(name+"Weights","最小 "+percentage(Math.min(...w))+" · 最大 "+percentage(Math.max(...w))+" · 100个检查点");
      const bars=$(name+"Bars");bars.replaceChildren();
      const scale=Math.max(...w);
      w.forEach((v,i)=>{const b=document.createElement("span");b.style.height=(v/scale*65)+"px";b.title="第"+(i+1)+"轮："+percentage(v);bars.append(b);});
    }
    const ref=document.createElement("tr");ref.className="reference";
    for(const v of ["理论","公平随机期望","—",numeric(report.fairReference.meanHits),numeric(report.fairReference.meanNll),"0.000000"]){const td=document.createElement("td");td.textContent=v;ref.append(td)}
    tbody.append(ref);
    const check=report.productionVerification;
    if(check?.agents?.joy?.sealedPredictionReproduced===true&&check?.agents?.kane?.sealedPredictionReproduced===true)
      set("sealed",check.issue+"期 · 两组 V2 原封存号码一致；状态数值差异见报告");
    else set("sealed","无现役封存复现证据");
    const h=report.liveHistorySnapshot;
    if(h) set("history",h.scoredDraws+"期 · Joy "+h.cumulativeHits.joy+" / Kane "+h.cumulativeHits.kane);
    else set("history","未提供账本快照");
  }
  Promise.all([load("quantum-v3-report.json"),load("quantum-v3-experiment-memory.json")])
    .then(([report,memory])=>render(report,memory))
    .catch(()=>set("status","研究报告尚不可用或未通过读取校验，不能据此晋级。"));
})();

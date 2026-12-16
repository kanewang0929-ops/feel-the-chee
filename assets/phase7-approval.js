"use strict";
(() => {
  const $=id=>document.getElementById(id);
  const read=file=>fetch("./data/"+file,{cache:"no-store"}).then(r=>{if(!r.ok)throw Error("资料不可用");return r.json()});
  Promise.all([read("phase7-production-approval.json"),read("joy-kane-dashboard.json")]).then(([record,dashboard])=>{
    if(record.status!=="approved"||record.automaticPromotion!==false||record.checkpointCount!==100||
       record.baseEngines.kane!=="7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5")throw Error("批准记录不一致");
    const route=dashboard.phase7Release, lock=dashboard.livePredictionLock, states=dashboard.agentStates||{};
    const active=route?.status==="approved"&&states.joy?.checkpointCount===100&&states.kane?.checkpointCount===100&&
       states.joy.modelVersion===record.versions.joy&&states.kane.modelVersion===record.versions.kane;
    $("approval").textContent=active?"已批准 · 新模型已正式封存":"已批准 · 下一次有效封存生效";
    $("approvalStatus").textContent="人工批准："+record.approvalDate+" · 不自动晋级";
    $("releaseLive").textContent=active?"正式封存："+lock.issue+"期 · Joy V3.0 / Kane 7f5b4624 + V3.0，全部100个检查点":
      "已批准；"+(lock?"当前 "+lock.issue+" 期原封存号码保持不变。":"尚无正式封存。")+"等待当前实际结果及匹配最新档案的完整训练批次。";
    if(route?.status==="blocked")$("releaseLive").textContent="批准配置核验失败 · 不生成新预测；原封存不变。";
  }).catch(()=>{$("releaseLive").textContent="暂无法核实正式发布状态；原封存不会因此改变。"});
})();

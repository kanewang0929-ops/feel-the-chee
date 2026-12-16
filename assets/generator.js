/* Independent, read-only filtered random number generator. Never changes model/ledger data. */
(function(root,factory){
  "use strict";
  const api=factory();
  if(typeof module==="object"&&module.exports){module.exports=api;return;}
  api.mount({
    document:root.document,
    readInitial:()=>loadDuelPayload(),
    readFresh:()=>fetchJson(DUEL_DASHBOARD_URL),
    officialPrediction,
    randomIndex:count=>api.cryptoIndex(count,root.crypto)
  });
})(typeof window!=="undefined"?window:globalThis,function(){
  "use strict";
  const AREAS={front:{size:35,picks:5,label:"前区"},back:{size:12,picks:2,label:"后区"}};
  const AGENTS=["joy","kane"];
  const fmt=n=>String(n).padStart(2,"0");
  const sorted=values=>Array.from(values).sort((a,b)=>a-b);
  const empty=()=>({front:new Set(),back:new Set()});
  function sealedPredictions(payload,official){
    if(!payload||typeof payload!=="object")return null;
    const lock=payload.livePredictionLock, next=payload.nextForecast;
    if(!lock||!next||!lock.lockedAt||!lock.issue||!lock.date||
       String(lock.issue)!==String(next.targetIssue)||lock.date!==next.targetDate)return null;
    const tickets={};
    for(const name of AGENTS){
      const result=official(payload,name);
      if(!result?.sealed||result.results?.length!==1||
         String(result.targetIssue)!==String(lock.issue)||result.targetDate!==lock.date)return null;
      const ticket=result.results[0], normalized={};
      for(const [area,config] of Object.entries(AREAS)){
        if(!Array.isArray(ticket[area])||ticket[area].length!==config.picks)return null;
        const values=ticket[area].map(Number);
        if(new Set(values).size!==config.picks||values.some(n=>!Number.isInteger(n)||n<1||n>config.size))return null;
        normalized[area]=new Set(values);
      }
      tickets[name]=normalized;
    }
    return {issue:String(lock.issue),date:lock.date,tickets};
  }
  function pool(sealed,manual,area){
    const config=AREAS[area];
    const automatic=new Set();
    if(sealed)for(const name of AGENTS)for(const n of sealed.tickets[name][area])automatic.add(n);
    const excluded=new Set([...automatic,...manual[area]]);
    const available=Array.from({length:config.size},(_,i)=>i+1).filter(n=>!excluded.has(n));
    return {automatic,excluded,available};
  }
  // Rejection sampling avoids modulo bias; each combination in the
  // restricted pool is equally likely under the browser's random source.
  function cryptoIndex(count,crypto){
    if(!Number.isInteger(count)||count<1||count>35||!crypto?.getRandomValues)throw new Error("随机源不可用");
    const limit=Math.floor(0x100000000/count)*count;
    const value=new Uint32Array(1);
    do{crypto.getRandomValues(value);}while(value[0]>=limit);
    return value[0]%count;
  }
  function generate(sealed,manual,randomIndex){
    if(!sealed)throw new Error("必须先核验两组封存预测");
    const output={};
    for(const [area,config] of Object.entries(AREAS)){
      const available=pool(sealed,manual,area).available;
      if(available.length<config.picks)throw new Error(config.label+"剩余号码不足");
      const chosen=[];
      for(let i=0;i<config.picks;i++){
        const index=randomIndex(available.length);
        if(!Number.isInteger(index)||index<0||index>=available.length)throw new Error("无效随机源");
        chosen.push(available.splice(index,1)[0]);
      }
      output[area]=sorted(chosen);
    }
    return output;
  }
  function mount({document,readInitial,readFresh,officialPrediction,randomIndex}){
    const $=id=>document.getElementById(id);
    const container=$("generator");
    if(!container)return null;
    const manual=empty();
    const buttons={front:new Map(),back:new Map()};
    const submit=$("generatorSubmit"),reset=$("generatorReset"),refresh=$("generatorRefresh");
    const status=$("generatorSourceStatus"),sources=$("generatorSources"),output=$("generatorResult"),eligibility=$("generatorEligibility");
    let sealed=null,loading=true,error="",result=null,request=0;
    const label=(name)=>name==="joy"?"Joy":"Kane";
    const create=(tag,cls,text="")=>{const element=document.createElement(tag);element.className=cls;element.textContent=text;return element;};

    function showResult(){
      output.replaceChildren();
      if(!result){output.textContent="请选择需要排除的号码，再点击生成。";return;}
      const line=create("div","generator-output-numbers numbers");
      for(const n of result.front)line.append(create("span","ball",fmt(n)));
      line.append(create("span","plus","+"));
      for(const n of result.back)line.append(create("span","ball back",fmt(n)));
      output.append(line,create("p","generator-result-caption","依据 "+sealed.issue+" 期封存号码及当前手动排除范围随机生成。"));
    }

    function render(){
      status.textContent=loading?"正在核验当前封存预测…":sealed?"已核验 "+sealed.issue+" 期 · "+sealed.date+" · 两组号码均已自动排除":error||"当前没有两组有效封存预测，暂不能生成。";
      status.dataset.state=loading?"loading":sealed?"ready":"error";
      refresh.disabled=loading;
      sources.replaceChildren();
      if(sealed)for(const name of AGENTS){
        const card=create("div","generator-source "+name);
        card.append(create("strong","",label(name)+" · 自动排除"),
          create("span","", "前区 "+sorted(sealed.tickets[name].front).map(fmt).join("  ")+" · 后区 "+sorted(sealed.tickets[name].back).map(fmt).join("  ")));
        sources.append(card);
      }
      const counts={};
      for(const [area,config] of Object.entries(AREAS)){
        const p=pool(sealed,manual,area);counts[area]=p.available.length;
        for(const [number,button] of buttons[area]){
          const names=sealed?AGENTS.filter(name=>sealed.tickets[name][area].has(number)):[];
          const chosen=manual[area].has(number), auto=names.length>0;
          button.disabled=auto;
          button.dataset.state=auto?"automatic":chosen?"manual":"available";
          button.setAttribute("aria-pressed",String(chosen||auto));
          const description=auto?"自动排除："+names.map(label).join("、")+(chosen?"（同时手动排除）":""):chosen?"已手动排除，点击恢复":"可用，点击排除";
          button.setAttribute("aria-label",config.label+" "+fmt(number)+"，"+description);
          button.title=description;
          button.lastElementChild.textContent=auto?names.map(n=>n==="joy"?"J":"K").join("+"):chosen?"排除":"";
        }
        const counter=$(area==="front"?"generatorFrontCount":"generatorBackCount");
        counter.textContent="剩余 "+p.available.length+" / "+config.size+" · 已排除 "+p.excluded.size+"（自动 "+p.automatic.size+" · 手动 "+manual[area].size+"，重叠不重复计数）";
        counter.dataset.state=p.available.length<config.picks?"error":"ready";
      }
      const enough=Object.entries(AREAS).every(([a,c])=>counts[a]>=c.picks);
      submit.disabled=loading||!sealed||!enough;
      reset.disabled=!manual.front.size&&!manual.back.size;
      eligibility.textContent=!enough?"剩余号码不足：前区至少 5 个，后区至少 2 个。请恢复部分手动排除。":
        loading?"核验完成后即可生成。":!sealed?"须先取得 Joy 与 Kane 当前同一期的有效封存预测。":"可以生成 · 所有自动及手动排除号码均不参与抽样。";
      showResult();
    }

    for(const [area,config] of Object.entries(AREAS)){
      const grid=$(area==="front"?"generatorFront":"generatorBack");
      for(let n=1;n<=config.size;n++){
        const button=create("button","generator-number");
        button.type="button";
        button.append(create("span","generator-num",fmt(n)),create("small","generator-source-mark"));
        button.addEventListener("click",()=>{
          if(button.disabled)return;
          if(manual[area].has(n))manual[area].delete(n);else manual[area].add(n);
          result=null;render();
        });
        buttons[area].set(n,button);grid.append(button);
      }
    }

    async function load(read,makeTicket=false){
      const version=++request;
      loading=true;result=null;error="";render();
      try{
        const payload=await read();
        if(version!==request)return;
        sealed=sealedPredictions(payload,officialPrediction);
        if(!sealed)error="未取得 Joy 与 Kane 同一期的有效封存预测。请稍后刷新。";
        if(makeTicket&&sealed&&Object.entries(AREAS).every(([a,c])=>pool(sealed,manual,a).available.length>=c.picks)){
          try{result=generate(sealed,manual,randomIndex);}
          catch(err){error="随机生成失败，请重试。";result=null;}
        }
      }catch(err){
        if(version===request){sealed=null;error="封存预测读取失败。为避免使用过期号码，暂不生成，请刷新重试。";}
      }finally{
        if(version===request){loading=false;render();if(error&&sealed)eligibility.textContent=error;}
      }
    }

    reset.addEventListener("click",()=>{manual.front.clear();manual.back.clear();result=null;render();});
    refresh.addEventListener("click",()=>load(readFresh));
    submit.addEventListener("click",()=>{if(!submit.disabled)load(readFresh,true);});
    render();
    const ready=load(readInitial);
    return {ready,refresh:()=>load(readFresh),manual,buttons};
  }
  return {AREAS,empty,sealedPredictions,pool,cryptoIndex,generate,mount};
});

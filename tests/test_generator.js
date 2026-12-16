/* Read-only generator contracts: exclusions, source validation, random sampling, UI. */
const assert=require("node:assert/strict");
const test=require("node:test");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const gen=require("../assets/generator.js");
const root=path.resolve(__dirname,"..");
const app=vm.createContext({
  document:{querySelectorAll:()=>[],getElementById:()=>null},window:{addEventListener(){}},
  location:{hash:""},history:{},console,Intl,AbortController,setTimeout,clearTimeout
});
vm.runInContext(fs.readFileSync(path.join(root,"assets/app.js"),"utf8").replace(/\nloadDraws\(\);\nloadForecast\(\);/,""),app);
const official=app.officialPrediction;
function payload(issue="26144",date="2026-12-16",status="awaiting_result"){
  const ticket=(front,back)=>({targetIssue:issue,targetDate:date,results:[{front,back}]});
  return {predictionGate:{status},livePredictionLock:{issue,date,lockedAt:"2026-12-14T16:33:43Z"},
    nextForecast:{targetIssue:issue,targetDate:date,
      joy:ticket(["05","09","15","26","30"],["05","10"]),
      kane:ticket(["13","15","24","27","29"],["02","06"])}};
}
const input=payload();
const sealed=gen.sealedPredictions(input,official);

test("front and back unions deduplicate agent and manual overlaps independently",()=>{
  const manual=gen.empty();
  manual.front.add(15);manual.front.add(2);manual.back.add(5);manual.back.add(9);
  const front=gen.pool(sealed,manual,"front"),back=gen.pool(sealed,manual,"back");
  assert.equal(front.automatic.size,9);assert.equal(front.excluded.size,10);assert.equal(front.available.length,25);
  assert.equal(back.automatic.size,4);assert.equal(back.excluded.size,5);assert.equal(back.available.length,7);
  assert.equal(front.available.includes(10),true,"Joy back 10 must not remove front 10");
  assert.equal(back.available.includes(1),true);
});

test("rejects missing, blocked, stale, mismatched and malformed sealed predictions",()=>{
  for(const mutate of [
    p=>delete p.livePredictionLock,p=>delete p.nextForecast.kane,
    p=>p.predictionGate.status="blocked",p=>p.predictionGate.status="awaiting_batch",
    p=>p.livePredictionLock.issue="26145",
    p=>p.nextForecast.kane.targetDate="2026-12-19",
    p=>p.nextForecast.joy.results[0].front=["05","05","15","26","30"],
    p=>p.nextForecast.joy.results[0].back=["00","10"],
    p=>p.nextForecast.kane.results.push(p.nextForecast.kane.results[0]),
  ]){
    const p=payload();mutate(p);assert.equal(gen.sealedPredictions(p,official),null);
  }
  assert.equal(gen.sealedPredictions(null,official),null);
});

test("generator never emits duplicates or excluded numbers; does not mutate inputs",()=>{
  const manual=gen.empty();manual.front.add(1);manual.front.add(2);manual.back.add(12);
  const before=JSON.stringify(input);
  for(let i=0;i<100;i++){
    const result=gen.generate(sealed,manual,count=>gen.cryptoIndex(count,globalThis.crypto));
    assert.equal(result.front.length,5);assert.equal(result.back.length,2);
    for(const area of ["front","back"]){
      const p=gen.pool(sealed,manual,area);
      assert.equal(new Set(result[area]).size,result[area].length);
      assert.deepEqual(result[area],result[area].slice().sort((a,b)=>a-b));
      assert.ok(result[area].every(n=>p.available.includes(n)));
    }
  }
  assert.equal(JSON.stringify(input),before);
  assert.deepEqual(Array.from(manual.front),[1,2]);
  assert.throws(()=>gen.generate(null,manual,()=>0),/核验/);
});

test("exact minimum pool generates the only valid combination; smaller pools fail",()=>{
  const manual=gen.empty();
  for(const a of ["front","back"]){
    const p=gen.pool(sealed,manual,a).available;
    for(const n of p.slice(gen.AREAS[a].picks))manual[a].add(n);
  }
  const expected=Object.fromEntries(["front","back"].map(a=>[a,gen.pool(sealed,manual,a).available]));
  assert.deepEqual(gen.generate(sealed,manual,()=>0),expected);
  manual.back.add(expected.back[0]);
  assert.throws(()=>gen.generate(sealed,manual,()=>0),/后区剩余号码不足/);
  manual.back.clear();
  manual.front.add(expected.front[0]);
  assert.throws(()=>gen.generate(sealed,manual,()=>0),/前区剩余号码不足/);
});

test("random index rejection eliminates modulo bias and validates output",()=>{
  const values=[0xffffffff,4];let calls=0;
  assert.equal(gen.cryptoIndex(3,{getRandomValues(arr){arr[0]=values[calls++];return arr;}}),1);
  assert.equal(calls,2);
  assert.throws(()=>gen.cryptoIndex(0,globalThis.crypto));
  assert.throws(()=>gen.generate(sealed,gen.empty(),count=>count),/无效随机源/);
});

class Element{
  constructor(){this.children=[];this.dataset={};this.attrs={};this.listeners={};this.textContent="";this.disabled=false;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;this.textContent="";}
  setAttribute(key,value){this.attrs[key]=value;}
  addEventListener(type,fn){this.listeners[type]=fn;}
  get lastElementChild(){return this.children.at(-1);}
  click(){if(!this.disabled)return this.listeners.click?.();}
}
const settle=()=>new Promise(r=>setImmediate(r));
test("interactive panel shows 35+12 buttons, overlap sources, reset and revalidates before generating",async()=>{
  let fresh=payload(),reads=0; const nodes={};
  const document={getElementById(id){return nodes[id]??(nodes[id]=new Element());},createElement(){return new Element();}};
  const ui=gen.mount({document,readInitial:async()=>payload(),readFresh:async()=>{reads++;return fresh;},officialPrediction:official,randomIndex:()=>0});
  await ui.ready;
  assert.equal(nodes.generatorFront.children.length,35);assert.equal(nodes.generatorBack.children.length,12);
  assert.match(nodes.generatorSourceStatus.textContent,/26144/);
  assert.equal(ui.buttons.front.get(15).dataset.state,"automatic");
  assert.equal(ui.buttons.front.get(15).disabled,true);
  assert.equal(ui.buttons.front.get(15).lastElementChild.textContent,"J+K");
  const btn=ui.buttons.front.get(1);btn.click();assert.equal(btn.dataset.state,"manual");assert.equal(btn.attrs["aria-pressed"],"true");
  assert.match(nodes.generatorFrontCount.textContent,/剩余 25/);
  for(const n of gen.pool(sealed,ui.manual,"back").available)ui.buttons.back.get(n).click();
  assert.equal(nodes.generatorSubmit.disabled,true);
  assert.match(nodes.generatorEligibility.textContent,/剩余号码不足/);
  nodes.generatorReset.click();assert.equal(btn.dataset.state,"available");assert.equal(ui.buttons.front.get(15).disabled,true);
  assert.equal(nodes.generatorSubmit.disabled,false);
  btn.click();nodes.generatorSubmit.click();await settle();
  assert.equal(reads,1);
  const generated=nodes.generatorResult.children[0].children;
  assert.equal(generated.length,8);assert.equal(generated[0].textContent,"02");
  // A refreshed newer draw may change automatic exclusions.
  fresh=payload("26145","2026-12-19");
  fresh.nextForecast.joy.results[0].front=["02","09","15","26","30"];
  await ui.refresh();
  assert.equal(ui.buttons.front.get(2).disabled,true);
  assert.equal(ui.buttons.front.get(5).disabled,false);
  assert.equal(ui.buttons.front.get(1).dataset.state,"manual");
  assert.equal(nodes.generatorResult.children.length,0);
  // Blocked new data must clear the old output and not produce substitutes.
  fresh.predictionGate.status="awaiting_batch";
  nodes.generatorSubmit.click();await settle();
  assert.equal(nodes.generatorSubmit.disabled,true);
  assert.match(nodes.generatorSourceStatus.textContent,/未取得/);
  assert.equal(nodes.generatorResult.children.length,0);
});
test("initial or fresh fetch failures fail closed with a recoverable refresh",async()=>{
  let fail=true;const nodes={};
  const document={getElementById(id){return nodes[id]??(nodes[id]=new Element());},createElement(){return new Element();}};
  const readFresh=async()=>{if(fail)throw Error("network");return payload();};
  const ui=gen.mount({document,readInitial:readFresh,readFresh,officialPrediction:official,randomIndex:()=>0});
  await ui.ready;
  assert.equal(nodes.generatorSubmit.disabled,true);assert.match(nodes.generatorSourceStatus.textContent,/读取失败/);
  fail=false;await ui.refresh();assert.equal(nodes.generatorSubmit.disabled,false);
  fail=true;nodes.generatorSubmit.click();await settle();
  assert.equal(nodes.generatorSubmit.disabled,true);assert.equal(nodes.generatorResult.children.length,0);
});
test("page has an accessible generator tab and independent explanatory hints",()=>{
  const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
  assert.match(html,/id="tab-generator"[^>]+aria-controls="generator"/);
  assert.match(html,/id="generator"[^>]+aria-labelledby="tab-generator"/);
  assert.match(html,/assets\/generator\.js/);
  assert.match(html,/不会改变任何合法组合在公平独立开奖中的中奖概率/);
});

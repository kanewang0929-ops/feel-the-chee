const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root=path.resolve(__dirname,"..");
const html=fs.readFileSync(path.join(root,"phase7.html"),"utf8");
const source=fs.readFileSync(path.join(root,"assets/phase7.js"),"utf8");
function fixture(){
  const metrics={totalHits:10,meanHits:1,meanNll:17};
  const roles=Object.fromEntries(["production","ensemble","equalEnsemble","random"].map(r=>[r,metrics]));
  return {status:"research_only",approval:{required:true,granted:false},completedCycles:100,
    specification:{cycles:100},batchId:"fixture",archive:{validDrawCount:210,lastDate:"2026-12-14",lastIssue:"26143"},
    scoredDraws:10,traceDigest:"test",fairReference:{meanHits:1.047619,meanNll:16.880102},
    agents:{joy:roles,kane:roles},final:{joy:{weights:Array(100).fill(.01)},kane:{weights:Array(100).fill(.01)}},
    productionVerification:{issue:"26144",agents:{joy:{sealedPredictionReproduced:true},kane:{sealedPredictionReproduced:true}}},
    liveHistorySnapshot:{scoredDraws:8,cumulativeHits:{joy:7,kane:8}}};
}
function element(){return {textContent:"",children:[],style:{},append(...args){this.children.push(...args)},replaceChildren(){this.children=[]}}}
async function render(report,memory){
  const ids=Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],element()]));
  const ctx={document:{getElementById:id=>ids[id],createElement:element},fetch:async url=>({ok:true,json:async()=>url.includes("memory")?memory:report})};
  vm.runInNewContext(source,ctx);
  await new Promise(resolve=>setImmediate(resolve));
  return ids;
}
test("Chinese research view shows exactly 100 checkpoints per family and benchmark rows", async()=>{
  const report=fixture(); const ids=await render(report,[{report}]);
  assert.equal(ids.cycles.textContent,"100 / 100");
  assert.equal(ids.comparison.children.length,9);
  assert.equal(ids.joyBars.children.length,100);
  assert.equal(ids.kaneBars.children.length,100);
  assert.match(ids.sealed.textContent,/原封存号码一致/);
  assert.match(ids.history.textContent,/8期/);
});
test("incomplete or promoted report fails closed; missing charts remain empty",async()=>{
  for(const mutate of [r=>r.completedCycles=99,r=>r.approval.granted=true,r=>r.final.joy.weights.pop()]){
    const report=fixture();mutate(report);
    const ids=await render(report,[{report}]);
    assert.match(ids.status.textContent,/不能据此晋级/);
    assert.equal(ids.comparison.children.length,0);
  }
});
test("research navigation, explanatory hints, and explicit no-promotion copy",()=>{
  assert.match(html,/<html lang="zh-CN">/);
  assert.match(html,/<details><summary>/);
  assert.match(html,/未批准晋级/);
  assert.match(fs.readFileSync(path.join(root,"simulation.html"),"utf8"),/href="\.\/phase7.html"/);
});

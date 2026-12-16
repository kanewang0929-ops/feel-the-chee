const test=require("node:test"), assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const root=path.resolve(__dirname,".."),html=fs.readFileSync(path.join(root,"phase7.html"),"utf8"),
 source=fs.readFileSync(path.join(root,"assets/phase7-mixed.js"),"utf8");
const legacy="7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5";
function fixture(){
 const m={totalHits:10,meanHits:1,meanNll:17};
 const group={checkpointCount:100,ensembleVersion:"v3.0-quantum-ensemble",baseVersion:"v2.0-quantum-chronological",weightRange:[.005,.02],candidate:m,currentProduction:m,equalEnsemble:m,sampledRandom:m,deltaMeanHits:0,deltaMeanNll:0};
 return {schemaVersion:2,experimentId:"phase7-mixed-all100",status:"review_only",automaticPromotion:false,approvalRequired:true,completedCycles:100,scoredDraws:10,batchId:"test",candidateDigest:"candidate",traceDigest:"trace",
   productionEngineDigest:"9b688fc6045a0b716ad540b981016da77f879307577b682c4d4194edca6f5f23",
   legacyEngineDigest:legacy,routes:[{...group,agent:"joy",role:"ensemble",version:"v3.0-quantum-ensemble"},
    {...group,agent:"kane",role:"ensemble",version:"v2.0-quantum-chronological",engineDigest:legacy}],
   fairReference:{meanHits:1.047619,meanNll:16.880102},
   legacyLiveCohorts:[{engineDigest:legacy,scoredDraws:2,totalHits:5,meanHits:2.5,meanNll:16.598851,issues:["26137","26138"]}]};
}
function el(){return {textContent:"",children:[],append(...x){this.children.push(...x)}}}
async function render(report){
 const ids=Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],el()]));
 const memory=[{hash:"first"}, {previousHash:"first",report:{batchId:"phase7-mixed-all100:"+report.batchId,candidateDigest:report.candidateDigest,traceDigest:report.traceDigest}}];
 vm.runInNewContext(source,{document:{getElementById:id=>ids[id],createElement:el},fetch:async url=>({ok:true,json:async()=>url.includes("memory")?memory:report})});
 await new Promise(resolve=>setImmediate(resolve));return ids;
}
test("mixed review renders selected routes, matched historical controls, and separately-labelled live cohort",async()=>{
 const ids=await render(fixture());
 assert.match(ids.mixedStatus.textContent,/100 \/ 100/);
 assert.equal(ids.mixedComparison.children.length,9);
 assert.match(ids.mixedMemory.textContent,/2 条/);
 assert.equal(ids.mixedCohorts.children.length,1);
 assert.match(ids.mixedCohorts.children[0].children[0].textContent,/7f5b4624/);
 assert.match(ids.mixedKane.textContent,/100\/100 检查点/);
});
test("mixed review fails closed for wrong engine, promotion, incomplete batch, or Kane single checkpoint",async()=>{
 for(const mutate of [r=>r.legacyEngineDigest="bad",r=>r.automaticPromotion=true,r=>r.completedCycles=99,r=>r.routes[1].role="production",r=>r.routes[1].checkpointCount=99]){
   const r=fixture();mutate(r);const ids=await render(r);assert.match(ids.mixedStatus.textContent,/不得晋级/);assert.equal(ids.mixedComparison.children.length,0);
 }
});

const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const root=path.resolve(__dirname,"..");
const src=fs.readFileSync(path.join(root,"assets/phase7-approval.js"),"utf8"),record=JSON.parse(fs.readFileSync(path.join(root,"data/phase7-production-approval.json")));
async function render(dashboard){
 const ids=Object.fromEntries(["releaseLive","approval","approvalStatus"].map(id=>[id,{textContent:""}]));
 vm.runInNewContext(src,{document:{getElementById:id=>ids[id]},fetch:async url=>({ok:true,json:async()=>url.includes("approval")?record:dashboard})});
 await new Promise(r=>setImmediate(r));return ids;
}
test("approved release distinguishes original seal from new checkpoint seal",async()=>{
 let ids=await render({livePredictionLock:{issue:"26144"},agentStates:{},phase7Release:{status:"approved"}});
 assert.match(ids.releaseLive.textContent,/26144 期原封存号码保持不变/);
 ids=await render({livePredictionLock:{issue:"26145"},phase7Release:{status:"approved"},agentStates:Object.fromEntries(["joy","kane"].map(n=>[n,{modelVersion:record.versions[n],checkpointCount:100}]))});
 assert.match(ids.releaseLive.textContent,/正式封存：26145期/);
 assert.match(ids.approval.textContent,/已正式封存/);
});

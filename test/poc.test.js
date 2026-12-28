const test=require('node:test');
const assert=require('node:assert/strict');
const {panel}=require('../src/poc');
const left={team:'Boca Juniors',player:'A'},right={team:'Real Madrid',player:'B'};
const state={matches:[{id:1,left,right}],phase2:{oitavas:[],quartas:[],semis:[]},phase3:{}};
const request={key:'1:1',durationMinutes:15,substitutions:5,sides:[left.team,'A',right.team,'B']};
async function setup(t,live,run){
  const server=panel({live,run,fetcher:async()=>({ok:true,json:async()=>state})});
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(()=>server.close());
  const origin='http://127.0.0.1:'+server.address().port;
  return (patch={},from=origin)=>fetch(origin+'/poc/prepare',{method:'POST',
    headers:{origin:from,'Content-Type':'application/json','X-Bridge':'poc'},
    body:JSON.stringify({...request,live,...patch})});
}
test('validation never starts Python',async t=>{
  const post=await setup(t,false,()=>assert.fail());
  assert.deepEqual(await (await post()).json(),{executed:false});
  assert.equal((await post({live:true})).status,409);
});
test('reject stale fixture, foreign origin and parallel preparation',async t=>{
  let release,start;
  const started=new Promise(resolve=>{start=resolve});
  const post=await setup(t,true,async(_,request,options)=>{
    start();
    await new Promise(resolve=>{release=resolve});
    assert.equal(options.panel,true);
    assert.equal(request.slot,8);
    assert.equal(request.homeKit,0);
    assert.equal(request.awayKit,0);
    return {ok:true,result:{screen_id:31,home_id:191,away_id:179,home_kit:0,away_kit:0,committed_subs:5,
      committed_duration_code:2,auto_kickoff:false,in_match:false,slot:8,elapsed_ms:1250}};
  });
  assert.equal((await post({},'http://other')).status,403);
  assert.equal((await post({sides:[]})).status,409);
  const first=post();
  await started;
  assert.equal((await post()).status,409);
  release();
  assert.deepEqual(await (await first).json(),{executed:true,minutes:15,substitutions:5,homeKit:0,awayKit:0,elapsedMs:1250});
});

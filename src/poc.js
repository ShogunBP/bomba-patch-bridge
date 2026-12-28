'use strict';
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { createServer } = require('./server');
const { getMatches } = require('./bracket');
const { buildBypassSpec, executeBypassPrepare } = require('./experimental/bypass');
const { resolveTeam } = require('./teams');

async function status() {
  const args = ['-3',path.resolve(__dirname,'../scripts/prepare_match_bypass.py'),'--status'];
  if (process.env.PCSX2_SSTATES_DIR) args.push('--sstates-dir',process.env.PCSX2_SSTATES_DIR);
  try {
    const {stdout} = await promisify(execFile)('py',args,{timeout:10000});
    return JSON.parse(stdout);
  } catch (e) {
    if (e.stdout) throw Error(JSON.parse(e.stdout).error);
    throw Error('Confira o Python (py -3), o PCSX2 e a porta 28011.');
  }
}

function panel({live=false, run=executeBypassPrepare, bracketUrl='http://127.0.0.1:3000', fetcher=fetch}={}) {
  let busy=false;
  const server=createServer({bracketUrl,fetcher});
  const fallback=server.listeners('request')[0];
  server.removeListener('request',fallback);
  const page=readFileSync(path.resolve(__dirname,'../public/poc.html'));
  server.on('request',async (req,res)=>{
    const send=(status,body)=>{
      res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});
      res.end(JSON.stringify(body));
    };
    const host=req.headers.host;
    if (!['localhost','127.0.0.1'].some(h=>host===h+':'+server.address().port)) return send(403,{});
    if (req.method==='GET' && ['/','/painel'].includes(req.url)){
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','X-Frame-Options':'DENY','Cache-Control':'no-store'});
      return res.end(page);
    }
    if (req.method==='GET' && req.url==='/poc/status'){
      if(!live || busy) return send(200,{live,busy});
      try {return send(200,{live,...await status()});}
      catch(e){return send(200,{live,error:e.message});}
    }
    if(req.method==='GET' && req.url==='/poc/games'){
      try{
        const matches=await getMatches(bracketUrl,fetcher);
        for(const m of matches) for(const side of [m.home,m.away]){
          side.id=resolveTeam(side.team)?.id;
          side.logo=/^\/uploads\/logos\/[\w.%+-]+$/.test(side.logo)? new URL(side.logo,bracketUrl).href:'';
        }
        return send(200,{matches});
      }catch{return send(502,{error:'Abra o placar e clique em Atualizar.'});}
    }
    if(req.method!=='POST'||req.url!=='/poc/prepare')return fallback(req,res);
    if(req.headers.origin!=='http://'+host || req.headers['content-type']!=='application/json'
      || req.headers['x-bridge']!=='poc')return send(403,{error:'Origem inválida.'});
    if(busy)return send(409,{error:'Preparação em andamento.'});
    busy=true;
    try{
      let raw='';
      for await(const chunk of req){raw+=chunk;if(raw.length>4096)return send(413,{});}
      const body=JSON.parse(raw);
      if(body.live!==live)return send(409,{error:'Modo alterado. Atualize o painel.'});
      const matches=await getMatches(bracketUrl,fetcher);
      const request={
        key:body.key,
        durationMinutes:body.durationMinutes,
        substitutions:body.substitutions,
        homeKit:body.homeKit??0,
        awayKit:body.awayKit??0,
        slot:8,
      };
      const v=buildBypassSpec(matches,request);
      if(!v.ok)return send(v.status,{error:'Confira o confronto e as regras · '+v.code});
      const m=matches.find(x=>x.key===body.key);
      if(JSON.stringify([m.home.team,m.home.player,m.away.team,m.away.player])!==JSON.stringify(body.sides))
        return send(409,{error:'Confronto alterado. Atualize o painel.'});
      const s=v.spec;
      if(s.home.id===s.away.id)return send(422,{error:'Selecione times diferentes.'});
      if(!live)return send(200,{executed:false});
      const outcome=await run(matches,request,{panel:true});
      if(!outcome.ok)return send(outcome.status,{error:outcome.code+' · '+(outcome.error||'Verifique o PCSX2.')});
      const r=outcome.result;
      if(r.screen_id!==31||r.home_id!==s.home.id||r.away_id!==s.away.id||
         r.home_kit!==s.homeKit||r.away_kit!==s.awayKit||
         r.committed_subs!==s.substitutions||r.committed_duration_code!==s.durationCode||
         r.auto_kickoff!==false||r.in_match!==false||r.slot!==8)
        throw Error('Resultado não confirmado. Confira o emulador.');
      return send(200,{executed:true,elapsedMs:r.elapsed_ms,minutes:s.durationMinutes,substitutions:s.substitutions,homeKit:s.homeKit,awayKit:s.awayKit});
    }catch(e){return send(502,{error:e.message});}
    finally{busy=false;}
  });
  return server;
}
if(require.main===module){
  const port=Number(process.env.BRIDGE_PORT||3100);
  panel({live:process.argv.includes('--live'),bracketUrl:process.env.BRACKET_URL})
    .listen(port,'127.0.0.1',()=>console.log('Painel http://127.0.0.1:'+port));
}
module.exports={panel};

// Server only. Call after platform authentication and owner authorization.
import {checkTwItem} from './gnjoy.mjs';
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const cwd=fileURLToPath(new URL('.',import.meta.url));
export const tools=JSON.parse(readFileSync(new URL('./tools.json',import.meta.url),'utf8'));
import {makeQueue} from './character.mjs';
const run=makeQueue();
const calls=[];
export async function invoke(name,args,{enableGnjoy=false,enableRagnaPlace=false,reauthorize}={}) {
  if (!tools.some(t=>t.name===name)) throw Error('Unknown tool');
  const body=JSON.stringify({name,arguments:args});
  if (Buffer.byteLength(body)>131072) throw Error('Input too large');
  const now=Date.now();
  while(calls.length && calls[0]<=now-60000) calls.shift();
  if (calls.length>=60) throw Error('RATE_LIMIT');
  calls.push(now);
  return run(async()=>{
    if (reauthorize) await reauthorize();
    const local=await new Promise((resolve,reject)=>{
      const p=spawn('python3',['-B','-S','invoke.py'],{cwd,env:{PATH:process.env.PATH},stdio:['pipe','pipe','ignore'],timeout:enableGnjoy && name==='get_item' ? 23500 : 27000,killSignal:'SIGKILL'});
      let bytes=0;
      const chunks=[];
      p.on('error',()=>reject(Error('Python unavailable')));
      p.stdin.on('error',()=>reject(Error('Request rejected')));
      p.stdout.on('data',chunk=>{
        bytes+=chunk.length;
        if (bytes>2000000) p.kill('SIGKILL');
        else chunks.push(chunk);
      });
      p.on('close',(code,signal)=>{
        if (signal) return reject(Error('TIMEOUT'));
        if (code===2) return reject(Error('INVALID_ARGUMENT'));
        if(code!==0) return reject(Error('Calculation unavailable. Check inputs and runtime.'));
        try { resolve(JSON.parse(Buffer.concat(chunks).toString())); }
        catch { reject(Error('Invalid response')); }
      });
      p.stdin.end(body);
    });
    if (name==='get_item' && enableGnjoy===true && !args.include_kro) {
      local.tw_check=await checkTwItem(args.item_id,local.result,{enableRagnaPlace});
    }
    return local;
  });
}

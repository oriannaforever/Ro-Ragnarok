// In-process SDK transport only. Test principals never open a network listener.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {InMemoryTransport} from '@modelcontextprotocol/sdk/inMemory.js';
import {createRoServer} from './mcp.mjs';
import {verifySite,compareCase} from './verify.mjs';
import {verifyBuffs} from './verify-buffs.mjs';

assert.throws(() => createRoServer(), /owner session/);
let allowed = false;
const server = createRoServer({isOwner: async () => allowed});
const client = new Client({name: 'private-contract', version: '1.0.0'});
const [a,b] = InMemoryTransport.createLinkedPair();
await server.connect(a);
await client.connect(b);
async function run(name, args = {}) {
  const reply = await client.callTool({name, arguments: args});
  assert(!reply.isError, name);
  return reply.structuredContent;
}

try {
  await assert.rejects(client.listTools(), /Owner access/);
  await assert.rejects(run('get_item',{item_id:600030, owner:true}), /Owner access/);
  allowed = true;
  const {tools} = await client.listTools();
  assert.equal(tools.length, 17);
  assert(tools.every(t => t.annotations.readOnlyHint && !t.annotations.openWorldHint));
  await assert.rejects(run('get_item',{item_id:600030, url:'unused'}), /invalid arguments/);
  await assert.rejects(run('unknown'), /Unknown tool/);
  const item = await run('get_item',{item_id:600030});
  assert.equal(item.result.name,'黯淡冰晶雙手巨劍 [1]');
  assert.deepEqual(item.tw_check,{
    official_url:'https://event.gnjoy.com.tw/Ro/RoItemSearch',
    status:'not_checked',
  });
  const missing = await run('search_items',{query:'9999999'});
  assert.equal(missing.available,false);
  assert.deepEqual(missing.tw_check,item.tw_check);
  const mixed = await run('get_item',{item_id:600030,include_kro:true});
  assert.equal(mixed.tw_check,undefined);
  const load = name => JSON.parse(readFileSync(new URL('./fixtures/'+name+'.json',import.meta.url)));
  const ref = load('verification');
  const check = await verifySite(run,ref,{
    physical:load('physical'),magic:load('magic'),replacement:load('replacement')
  });
  console.log(JSON.stringify(check));
  assert.equal(check.passed,true);
  const timed = await verifyBuffs(run,load('magic'));
  console.log(JSON.stringify(timed));
  assert.equal(timed.passed,true);
  const incomplete = await compareCase({damage:{total_damage:0}},ref.physical.fields,ref.source);
  assert(incomplete.differences.includes("source_or_mode"));
  assert(incomplete.differences.includes("damage.total_damage_min"));
  assert(incomplete.differences.includes("damage.total_damage"));
  const receipt = await run('engine_info',{verify:true});
  assert.equal(receipt.verified,true);
  assert.equal(receipt.item_name,item.result.name);
  assert.match(receipt.run_id,/^[0-9a-f-]{36}$/);
  for (const type of ['physical','magic']) {
    const {min,max,hits} = check.results[type];
    assert.deepEqual(receipt[type],{min,max,hits});
  }
  await assert.rejects(run('engine_info',{verify:true,include_kro:true}), /engine_info/);
  allowed = false;
  await assert.rejects(run('engine_info',{verify:true}), /Owner access/);
  console.log('MCP OK: 17 tools, owner checks, revocation, item, device check and three native comparisons');
} finally {
  await client.close();
  await server.close();
}

// Simulated official host. No live traffic and no default permission to access it.
const webServer = createRoServer({isOwner:async()=>allowed,enableGnjoy:true,enableRagnaPlace:true});
const webClient = new Client({name:'gnjoy-contract',version:'1.0.0'});
const [left,right] = InMemoryTransport.createLinkedPair();
const originalFetch = globalThis.fetch;
let reads=0;
try {
  globalThis.fetch = async url => {
    reads++;
    if (reads === 2) {
      assert.equal(url,'https://ragnaplace.com/zh-t/ro/tw/item/600030');
      return new Response('',{status:403});
    }
    assert.equal(url,'https://event.gnjoy.com.tw/Ro/RoItemSearch');
    return new Response('<table><tr><th>ID</th><th>名稱</th><th>說明</th></tr><tr><td>600030</td><td>測試</td><td>測試文字</td></tr></table>',{headers:{'content-type':'text/html'}});
  };
  await webServer.connect(left);
  await webClient.connect(right);
  const get = (args={}) => webClient.callTool({name:'get_item',arguments:{item_id:600030,...args}});
  await assert.rejects(get(),/Owner access/);
  assert.equal(reads,0);
  allowed=true;
  const {tools}=await webClient.listTools();
  assert.deepEqual(tools.filter(t=>t.annotations.openWorldHint).map(t=>t.name),['get_item']);
  const {structuredContent:data}=await get();
  assert.equal(data.tw_check.status,'text_differs');
  assert.equal(data.tw_check.reference.status,'unavailable');
  assert.equal(data.result.name,'黯淡冰晶雙手巨劍 [1]');
  assert.equal((await get({include_kro:true})).structuredContent.tw_check,undefined);
  assert.equal(reads,2);
  console.log('MCP OK: simulated page, anonymous rejection, offline data preserved, mixed mode skipped');
} finally {
  globalThis.fetch=originalFetch;
  await webClient.close();
  await webServer.close();
}

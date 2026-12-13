// In-process SDK transport only. Test principals never open a network listener.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {InMemoryTransport} from '@modelcontextprotocol/sdk/inMemory.js';
import {createRoServer} from './mcp.mjs';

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
  const spec = JSON.parse(readFileSync(new URL('./fixtures/physical.json',import.meta.url)));
  const {build,overrides} = await run('create_character_build',spec);
  const {damage} = await run('calculate_build',{build,overrides});
  assert.deepEqual([damage.total_damage_min,damage.total_damage],[1854496,1974270]);
  allowed = false;
  await assert.rejects(run('engine_info'), /Owner access/);
  console.log('MCP OK: 17 tools, validation, owner checks, revocation, item 600030, physical',damage.total_damage);
} finally {
  await client.close();
  await server.close();
}

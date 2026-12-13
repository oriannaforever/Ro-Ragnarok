import {invoke,tools} from './bridge.mjs';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
assert.equal(tools.length,17);
assert(tools.every(t=>t.annotations.readOnlyHint && !t.annotations.openWorldHint));
await assert.rejects(invoke('unknown',{}));
await assert.rejects(invoke('calculate_build',{build:{},overrides:{formula_override:'1'}}));
assert.equal((await invoke('get_item',{item_id:600030})).result.name,'黯淡冰晶雙手巨劍 [1]');
for (const [name,lo,hi] of [['physical',1854496,1974270],['magic',809520,1114656]]) {
  const spec=JSON.parse(readFileSync(new URL('./fixtures/'+name+'.json',import.meta.url),'utf8'));
  const {build,overrides}=await invoke('create_character_build',spec);
  const result=await invoke('calculate_build',{build,overrides});
  assert.deepEqual([result.damage.total_damage_min,result.damage.total_damage],[lo,hi]);
  console.log(name,lo,hi);
}

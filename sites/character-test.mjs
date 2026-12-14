import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createSkillContext, selectItemById, makeQueue, checkSplitCast} from './character.mjs';

test('learned, granted and active are isolated',()=>{
  const nodes=[{code:'A',skill_id:1,max_level:3},{code:'B',skill_id:2,max_level:2,requires:[{code:'A',level:2}]}];
  const a=createSkillContext({1:1,2:1},nodes), b=createSkillContext({},nodes);
  assert.equal(a.missing.length,1);
  a.use(3); a.enable(1,3); a.enable(1,2);
  assert.equal(a.active(3),true);
  assert.equal(a.GetSkillLevel(3),0);
  assert.equal(a.GSklv(1),3);
  assert.equal(a.snapshot().learned_skills[1],1);
  assert.equal(b.GetSkillLevel(1),0);
  assert.equal(b.active(3),false);
  for (const wrong of [{3:1},{1:4},{1:true},{1:'1'}]) assert.throws(()=>createSkillContext(wrong,nodes));
});
test('homonyms require an actual ID',()=>{
  const rows=[{name:'x',id:1},{name:'x',id:2}];
  assert.throws(()=>selectItemById(rows,'x'),/1,2/);
  assert.equal(selectItemById(rows,'2').id,2);
});
test('negative hits are already in the total',()=>{
  const s={times:3,total_damage_min:9,total_damage:12,damage_by_hit_min:3,damage_by_hit:4};
  const d={skill:{hits:-3},raw_segments:[s],segments:[s],total_damage_min:9,total_damage:12};
  assert(checkSplitCast(d));
  assert.throws(()=>checkSplitCast({...d,total_damage:36}));
});
test('FIFO, overflow, deadline and recovery',async()=>{
  const q=makeQueue({concurrency:1,capacity:1,timeout:20});
  let release;
  const first=q(()=>new Promise(resolve=>{release=resolve;}));
  const pending=q(()=>1);
  await assert.rejects(q(()=>2),/BUSY/);
  release(0);
  assert.deepEqual(await Promise.all([first,pending]),[0,1]);
  const next=q(()=>new Promise(resolve=>{release=resolve;}));
  await assert.rejects(q(()=>1),/BUSY/);
  release();
  await next;
  assert.equal(await q(()=>3),3);
});

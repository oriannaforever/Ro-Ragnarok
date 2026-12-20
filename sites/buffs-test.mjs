import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createSkillContext} from './character.mjs';
import {createTimedBuffs} from './buffs.mjs';

const catalog = JSON.parse(readFileSync(new URL('./timed-buffs.json',import.meta.url)));
const buffs = createTimedBuffs(catalog);
const cast = {name:'魔法醒悟 Lv.3',cast_item:{item:400551,refine:12}};
test('hat removal retains only the cast until the TW deadline',()=>{
  for (const seconds of [0,119,120,121]) {
    const skills=createSkillContext({},[]);
    const {selected,other}=buffs.prepare([{...cast,elapsed_seconds:seconds},{id:10010}]);
    assert.deepEqual(other,[{id:10010}]);
    const [spell]=buffs.apply(selected,skills,assert.fail);
    assert.equal(spell.active,seconds<120);
    assert.equal(spell.remaining_seconds,Math.max(0,120-seconds));
    assert.equal(skills.active(2206),seconds<120);
    assert.equal(skills.GetSkillLevel(2206),0);
    assert.deepEqual(skills.snapshot().learned_skills,{});
  }
});
test('ring grants do not cast, explicit levels take precedence and both ignores apply once',()=>{
  for (const grade of ['N','A']) {
    const context=createSkillContext({},[]);
    const granted=grade==='A'?5:3;
    context.enable(2053,granted);
    assert.equal(buffs.apply([],context,assert.fail)[0].active,false);
    for (const entry of [{id:340},{name:'赎罪3'},{name:'贖罪',level:3}]) {
      const {selected}=buffs.prepare([entry],{'飾品右':{item:491123,grade}});
      const calls=[];
      const [result]=buffs.apply(selected,context,(...args)=>calls.push(args));
      const expected=entry.id?granted:3;
      assert.equal(result.actual_level,expected);
      assert.equal(result.available_level,granted);
      assert.deepEqual(calls,[['SetIgnoreDefRace_Percent',[9999,expected*5]],['SetIgnoreMdefRace',[9999,expected*5]]]);
    }
    const [expired]=buffs.apply([{id:340,level:3,elapsed_seconds:210}],context,assert.fail);
    assert.equal(expired.active,false);
  }
});
test('chat aliases and invalid selectors',()=>{
  assert.equal(buffs.lookup('魔法醒悟3').id,355);
  assert.equal(buffs.lookup('赎罪3').skill_id,2053);
  assert.equal(buffs.lookup('2206').id,355);
  assert.equal(buffs.itemTerm('炽天使 LT'),'墮落熾天使之戒-LT');
  for (const inputs of [[cast,{id:355}],[{...cast,level:4}],[{...cast,elapsed_seconds:-1}],
    [{...cast,cast_item:{item:400551,refine:11}}],[{...cast,cast_item:{item:400724,refine:12}}],
    [{id:340,level:6}],[{id:340,level:true}],[{id:340,note:'arbitrary'}],[{id:340,cast_item:cast.cast_item}]])
    assert.throws(()=>buffs.prepare(inputs));
});

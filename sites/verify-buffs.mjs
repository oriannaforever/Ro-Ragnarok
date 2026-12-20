// Run against the actual owner-only MCP dispatcher. No expected damage is sent.
export async function verifyBuffs(call, magic) {
  const info = await call('engine_info', {});
  const stats = {job:4307,base_level:magic.base_level,job_level:magic.job_level,stats:magic.stats,
    skill_id:5456,skill_level:1,monster_id:magic.monster_id,learned_skills:{5450:5,5456:1}};
  const weapon = {'右手(武器)':{item:640034,refine:12}};
  const hat = {item:400551,refine:12}, ring = {item:491123};
  const prepare = (equipment, buffs) => call('create_character_build',{...stats,equipment,buffs});
  const cast = {name:'魔法醒悟3',cast_item:hat};
  const first = await prepare({...weapon,'頭上':hat,'飾品右':ring},[{...cast,elapsed_seconds:119},{name:'赎罪'}]);
  const removed = await call('prepare_build',{native:first.build,equipment:{'頭上':null}});
  const active = await call('calculate_build',{build:removed,overrides:first.overrides});
  const expired = await prepare({...weapon,'飾品右':ring},[{...cast,elapsed_seconds:120},{name:'贖罪',level:3}]);
  const off = await call('calculate_build',{build:expired.build,overrides:expired.overrides});
  const gradeA = await prepare({...weapon,'飾品右':{...ring,grade:'A'}},[{name:'赎罪3'}]);
  const lower = await call('calculate_build',{build:gradeA.build,overrides:gradeA.overrides,detailed:true});
  const get = (rows,id) => rows?.find(x=>x.id===id);
  const spell = get(active.buff_status,355), blessing = get(active.buff_status,340);
  const after = get(off.buff_status,355), chosen = get(lower.character_trace?.buff_status,340);
  const checks = {
    features:['precast_magic','timed_buffs','expiatio_level'].every(k=>info.character_features?.[k]===true),
    removed:!removed['頭上_equip'] && spell?.active && spell.available_level===0 &&
      spell.actual_level===3 && spell.remaining_seconds===1,
    expired:after?.active===false && after.remaining_seconds===0 &&
      active.damage?.total_damage_min > off.damage?.total_damage_min,
    defaultRing:blessing?.active && blessing.actual_level===3 && blessing.ignore_def_mdef_pct===15,
    explicitLower:chosen?.available_level===5 && chosen.actual_level===3 && chosen.active &&
      lower.character_trace?.defenses?.mdef?.raw===30,
  };
  return {passed:Object.values(checks).every(v=>v===true),checks};
}

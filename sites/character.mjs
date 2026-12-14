// Server-side helpers for the existing JS engine. Pass only verified native
// skill-tree rows, item records and computed segments from the current request.
const invalid = message => { throw new TypeError(message); };

export function createSkillContext(learned, nodes) {
  if (!learned || typeof learned !== 'object' || Array.isArray(learned) ||
      Object.keys(learned).length > 512) invalid('Invalid learned_skills');
  const ids = new Map(nodes.filter(n => n.skill_id).map(n => [String(n.skill_id), n]));
  const codes = new Map(nodes.map(n => [n.code, n.skill_id]));
  const levels = new Map(), used = new Set(), missing = [];
  for (const [id, level] of Object.entries(learned)) {
    const row = ids.get(id);
    if (!row || !Number.isSafeInteger(level) || level < 0 ||
        !Number.isSafeInteger(row.max_level) || level > row.max_level) invalid('Invalid job skill or level '+id);
    if (level) levels.set(Number(id), level);
  }
  for (const id of levels.keys()) {
    for (const req of ids.get(String(id)).requires ?? []) {
      const parent = codes.get(req.code);
      if ((levels.get(parent) ?? 0) < req.level) missing.push({id,requires:parent??req.code,level:req.level});
    }
  }
  const learnedCopy = new Map(levels);
  const read = id => levels.get(Number(id)) ?? 0;
  return {
    missing, GetSkillLevel: read, GSklv: read,
    enable(id, level) {
      if (!Number.isSafeInteger(id) || id <= 0 || !Number.isSafeInteger(level) || level < 0) invalid('Invalid native grant');
      levels.set(id, Math.max(read(id), level));
    },
    use(id) { if (!Number.isSafeInteger(id) || id <= 0) invalid('Invalid active skill'); used.add(id); },
    active: id => used.has(id),
    snapshot: () => ({
      learned_skills: Object.fromEntries(learnedCopy),
      effective_skill_levels: Object.fromEntries(levels),
      used_skills: Object.fromEntries([...used].map(id => [id,true]))
    })
  };
}

// Never expand an explicitly selected ID to its homonyms. The host still
// validates slot, socket, enchant availability and script source.
export function selectItemById(records, requested) {
  const numeric = typeof requested === 'number' || (typeof requested === 'string' && /^[1-9]\d*$/.test(requested));
  const matches = records.filter(r => numeric ? r.id === Number(requested) :
    typeof requested === 'string' && requested && (r.name === requested || r.base_name === requested));
  if (matches.length !== 1) invalid('Missing or ambiguous item. Candidate IDs '+matches.slice(0,12).map(r=>r.id).join(','));
  return matches[0];
}

// The core already split a negative hit count. No further damage scaling.
export function checkSplitCast(damage) {
  const hits = damage.skill.hits;
  if (!Number.isSafeInteger(hits) || hits >= 0) invalid('Expected split cast');
  for (const set of [damage.raw_segments, damage.segments]) {
    if (!Array.isArray(set) || set.length !== 1) invalid('Expected a single main segment');
    const segment = set[0];
    if (segment.times !== -hits) invalid('Inconsistent number of hits');
    for (const suffix of ['', '_min']) {
      const total = damage['total_damage'+suffix];
      if (!Number.isFinite(total) || total < 0 || segment['total_damage'+suffix] !== total ||
          segment['damage_by_hit'+suffix] * segment.times !== total) invalid('Inconsistent cast total');
    }
  }
  return true;
}

// Queue requests before computation. Never replay an already started calculation.
export function makeQueue({concurrency=2, capacity=4, timeout=1800}={}) {
  let active=0;
  const waiting=[];
  return async function run(task) {
    if (active < concurrency) active++;
    else {
      if (waiting.length >= capacity) throw Error('BUSY');
      await new Promise((resolve,reject) => {
        const start = () => { clearTimeout(timer); resolve(); };
        const timer = setTimeout(() => {
          waiting.splice(waiting.indexOf(start),1);
          reject(Error('BUSY'));
        },timeout);
        waiting.push(start);
      });
    }
    try { return await task(); }
    finally {
      const next=waiting.shift();
      if (next) next();
      else active--;
    }
  };
}

// Private regression entry point. Expected values stay outside the tool inputs.
export async function verifyCharacter(call, fixture) {
  const results=[];
  for (const test of fixture.cases) {
    const input = structuredClone(fixture.inputs);
    input.skill_id = test.skill_id;
    const req=await call('create_character_build', input);
    const result=await call('calculate_build',{build:req.build,overrides:req.overrides,include_kro:false,detailed:true});
    const d=result.damage;
    const trace=result.character_trace;
    checkSplitCast(d);
    const checks={
      tw: result.include_kro===false && result.source?.mode === 'TW + pinned USER data',
      status: result.calculation_status==='partial' && result.unresolved_items?.length>0,
      skills: Object.entries(input.learned_skills).every(([k,v])=>trace?.effective_skill_levels?.[k]===v),
      equipment: Object.entries(input.equipment).every(([slot,v])=>trace?.items?.[slot+'_equip']?.id===v.item &&
        (v.cards??[]).every((c,i)=>typeof c!=='number'||trace.items[slot+'_card'+(i+1)]?.id===c)),
      combos: [2000004394,2000004395,2000004396].every(v=>result.equipment.triggered_combo_ids.includes(v)),
      mdef: trace?.defenses?.mdef?.raw===100 && trace?.defenses?.mres?.raw===0,
      ap: trace?.combat_state?.ap===input.combat_state.ap,
      cast: d.skill.hits===test.hits && d.total_damage===test.total && d.total_damage_min===test.total &&
        d.segments[0].damage_by_hit===test.per_hit
    };
    const failures = Object.keys(checks).filter(k=>!checks[k]);
    results.push({skill:test.skill_id,failures});
  }
  return {passed:results.length===2 && results.every(r=>r.failures.length===0),results};
}

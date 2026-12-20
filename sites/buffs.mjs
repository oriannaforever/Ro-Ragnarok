// Private Sites adapter. The caller owns the authenticated tool and the native
// equipment pass. Only the two reviewed TW buffs are intercepted here.
const fail = message => { throw new TypeError(message); };
const int = (v, min = 0) => Number.isSafeInteger(v) && v >= min && v <= 2147483647;
const object = v => v && typeof v === 'object' && !Array.isArray(v);
const only = (v, keys) => object(v) && Object.keys(v).every(k => keys.includes(k));

export function createTimedBuffs(catalog) {
  const {buffs, items, item_terms} = catalog;
  const magic = buffs['魔法省悟'], expiatio = buffs['贖罪'];
  const hat = items[400551], ring = items[491123];
  if (magic?.id !== 355 || magic.skill_id !== 2206 || expiatio?.id !== 340 ||
      expiatio.skill_id !== 2053 || hat?.id !== 355 || ring?.id !== 340 ||
      magic.levels[3]?.duration_seconds !== 120 || expiatio.levels[3]?.ignore_def_mdef_pct !== 15)
    fail('Invalid TW BUFF catalog');
  const byId = new Map(Object.entries(buffs).map(([name, spec]) => [spec.id, {name, ...spec}]));

  function lookup(value, search = true) {
    if (typeof value === 'number') return byId.get(value);
    if (typeof value !== 'string') return;
    const text = value.trim();
    const m = /^(.+?)(?:\s*(?:lv\.?\s*)?([0-9]{1,3}))?$/iu.exec(text);
    if (!m) return;
    for (const row of byId.values()) {
      if (search && [String(row.id), String(row.skill_id), row.code].includes(text.toUpperCase())) return row;
      if ([row.name, ...row.aliases].includes(m[1]))
        return m[2] ? {...row, requested_level:Number(m[2])} : row;
    }
  }

  // equipment is the resolved build, never free-form chat text. Freeze the
  // selected level on creation, then preserve it on whole-slot swaps.
  function prepare(entries, equipment = {}) {
    if (!Array.isArray(entries) || entries.length > 512) fail('Invalid buffs');
    const selected = [], other = [], seen = new Set();
    for (const entry of entries) {
      if (!object(entry) || Object.hasOwn(entry, 'name') === Object.hasOwn(entry, 'id') ||
          ('name' in entry && typeof entry.name !== 'string') || ('id' in entry && !int(entry.id,1)))
        fail('Use one BUFF id or name');
      const row = lookup(entry.name ?? entry.id, false);
      if (!row) {
        if ('cast_item' in entry || 'elapsed_seconds' in entry) fail('Unsupported BUFF source or timer');
        other.push(entry);
        continue;
      }
      if (!only(entry, ['name','id','level','cast_item','elapsed_seconds']) || seen.has(row.id))
        fail('Invalid or duplicate BUFF');
      seen.add(row.id);
      let level = row.requested_level;
      if ('level' in entry) {
        if (!int(entry.level,1) || (level !== undefined && level !== entry.level)) fail('Invalid BUFF level');
        level = entry.level;
      }
      const out = {id:row.id};
      if ('cast_item' in entry) {
        const source = entry.cast_item;
        if (!only(source,['item','refine']) || row.id !== 355 || source.item !== 400551 ||
            !int(source.refine,hat.min_refine) || level > hat.level) fail('Invalid precast hat or level');
        level ??= hat.level;
        out.cast_item = {...source};
      }
      const head = equipment['頭上'], right = equipment['飾品右'];
      if (row.id === 355 && head?.item === 400551 && int(head.refine,hat.min_refine)) level ??= hat.level;
      if (row.id === 340 && right?.item === 491123)
        level ??= ['A','4'].includes(String(right.grade).toUpperCase()) ? ring.grade_A_level : ring.level;
      if (level !== undefined) {
        if (!int(level,1) || !Object.hasOwn(row.levels,level)) fail('Unsupported BUFF level');
        out.level = level;
      }
      if ('elapsed_seconds' in entry) {
        if (!level || !int(entry.elapsed_seconds)) fail('Supply cast level and nonnegative elapsed_seconds');
        out.elapsed_seconds = entry.elapsed_seconds;
      }
      selected.push(out);
    }
    return {selected, other};
  }

  // Run once, after equipment grants and before skill damage. Do not pass
  // selected to the existing fixed BUFF loop. A prior cast never calls enable().
  function apply(selected, skills, applyNativeEffect) {
    const checked = prepare(selected);
    if (checked.other.length) fail('Use the normal BUFF path for unrelated effects');
    const result = [];
    for (const {id,skill_id,name,levels} of byId.values()) {
      const current = skills.GetSkillLevel(skill_id);
      const entry = checked.selected.find(e => e.id === id);
      if (!entry && !current) continue;
      const status = {name,id,available_level:current,active:false};
      result.push(status);
      if (!entry) continue;
      const level = entry.level ?? (id === 340 ? 5 : undefined);
      const spec = levels[level];
      if (entry.cast_item) status.cast_item = {...entry.cast_item};
      status.actual_level = null;
      if (spec) {
        status.selected_level = level;
        status.duration_seconds = spec.duration_seconds;
        status.timing = entry.level ? 'confirmed_active' : 'native_default';
        if (entry.elapsed_seconds !== undefined) {
          status.remaining_seconds = Math.max(0, spec.duration_seconds - entry.elapsed_seconds);
          status.timing = status.remaining_seconds ? 'active' : 'expired';
          if (!status.remaining_seconds) continue;
        }
      }
      if (id === 355) {
        skills.use(2206);
        status.active = skills.active(2206);
        if (entry.cast_item || current >= level) status.actual_level = level;
      } else {
        const pct = spec.ignore_def_mdef_pct;
        if (!int(pct,1) || pct > 100) fail('Invalid Expiatio data');
        applyNativeEffect('SetIgnoreDefRace_Percent',[9999,pct]);
        applyNativeEffect('SetIgnoreMdefRace',[9999,pct]);
        Object.assign(status,{active:true,actual_level:level,ignore_def_mdef_pct:pct});
      }
    }
    return result;
  }
  const itemTerm = text => {
    const k = text.replace(/[-\s]/g,'').toLowerCase();
    return Object.hasOwn(item_terms,k) ? item_terms[k] : text;
  };
  return {lookup, itemTerm, prepare, apply};
}

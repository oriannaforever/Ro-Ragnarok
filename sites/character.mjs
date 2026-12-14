// Server-side helpers for the existing JS engine. Pass only verified native
// skill-tree rows, item records and computed segments from the current request.
const invalid = message => { throw new TypeError(message); };

// Trusted groups and nodes come from Stage19. Reserve the latest skills first.
export function allocateSkillPoints(learned, nodes, groups) {
  const rows = groups.map(g => ({
    group:g.index, native_cap:g.max_points, used:0, remaining:g.max_points, funded_by:[]
  }));
  const pools=new Map(rows.map(r=>[r.group,r]));
  for (const node of new Map(nodes.filter(n=>n.skill_id).map(n=>[n.skill_id,n])).values()) {
    const cost=learned[node.skill_id] ?? 0;
    if (cost && !node.quest_skill) {
      const pool=pools.get(node.region??0);
      if (!pool) invalid('Missing skill group');
      pool.used+=cost;
    }
  }
  for (let i=rows.length-1;i>=0;i--) {
    const row=rows[i];
    row.shortfall=row.used;
    for (const pool of rows.slice(i)) {
      const paid=Math.min(row.shortfall,pool.remaining);
      if (paid) row.funded_by.push({group:pool.group,points:paid});
      row.shortfall-=paid;
      pool.remaining-=paid;
    }
  }
  return rows;
}

// Pass only the item record from the server's TW database, never a user query.
export function enchantSearchURL(item) {
  const name=item?.base_name||item?.name;
  if (!name) return null;
  const url=new URL('https://www.google.com/search');
  url.searchParams.set('q',name+' 附魔 site:ro.gnjoy.com.tw');
  return url.href;
}

export function optionProfiles(itemId, boxes, supplements) {
  const profiles=boxes.map(({profile,...box})=>({
    ...box,rows:profile?.rows??[],required:[],
    origin:profile?.rows?.length?'lapine_random_options.json':null
  }));
  for (const table of supplements) {
    const source=table.targets[itemId];
    if (!source) continue;
    let profile=profiles.find(p=>p.source_item_id===source);
    if (!profile) {
      profile={key:null,source_item_id:source};
      profiles.push(profile);
    }
    if (!profile.rows?.length)
      Object.assign(profile,{rows:table.rows,required:table.required,origin:table.source});
  }
  return profiles;
}

// Supply the pinned server-side option name map and the selected source's rows.
// Only structured numeric values are returned. Never execute the submitted text.
const compact = s => s.normalize('NFKC').toLowerCase().replace(/\s+|\^[a-f0-9]{6}/gu,'')
  .replace(/[。.]$/u,'').replaceAll('−','-').replaceAll('攻击后延迟','攻擊後延遲')
  .replaceAll('攻击速度增加','攻擊速度增加').replaceAll('变咏','變詠')
  .replaceAll('变动咏唱','變動詠唱').replaceAll('技能后延迟','技能後延遲')
  .replace(/治[癒愈]量/gu,'治療量').replace(/型(?:\(玩家除外\))?怪/gu,'型魔物')
  .replaceAll('無形型','無型').replaceAll('無形魔物','無型魔物')
  .replaceAll('龍族型','龍族').replaceAll('龍族怪','龍族魔物');
const aliases={
  VAR_PLUSASPDPERCENT:['攻擊後延遲-%d%%','攻速+%d%%','ASPD+%d%%'],
  DEC_SPELL_CAST_TIME:['變詠-%d%%'],VAR_MAXHPAMOUNT:['MaxHP+%d'],VAR_MAXSPAMOUNT:['MaxSP+%d']
};
export function resolveRolls(options, names, profile={}) {
  if (!Array.isArray(options)||!options.length||options.length>5) invalid('Invalid random options');
  const rows=profile.rows??[], seen=new Set(), records=[];
  for (const [index,raw] of options.entries()) {
    if (raw===null) continue;
    const entry=typeof raw==='string'?{text:raw}:raw;
    if (!entry || typeof entry!=='object' || Object.keys(entry).some(k=>!['code','text','value','box','source','line'].includes(k)))
      invalid('Invalid option record');
    const source=Object.hasOwn(entry,'source')?entry.source:'player';
    if (!['player','game_ui','replay'].includes(source) ||
        (entry.box!==undefined && (typeof entry.box!=='string' || entry.box!==profile.key)))
      invalid('Invalid option source');
    let {code,value}=entry;
    if (entry.text!==undefined) {
      if (typeof entry.text!=='string' || entry.text.length>160 || code!==undefined || value!==undefined)
        invalid('Invalid option text');
      const text=compact(entry.text), matches=new Map();
      for (const [key,label] of Object.entries(names)) {
        for (const template of [label,...(aliases[key]??[])]) {
          const tokens=compact(template.replaceAll('%%','%')).split('%d');
          if (tokens.length!==2) continue;
          const [a,b]=tokens, part=text.slice(a.length,text.length-b.length);
          if (text.startsWith(a)&&text.endsWith(b)&&/^[1-9]\d{0,5}$/.test(part))
            matches.set(key,Number(part));
        }
      }
      if (matches.size!==1) invalid('Ambiguous or unsupported option');
      [code,value]=matches.entries().next().value;
    }
    if (typeof code!=='string'||!Object.hasOwn(names,code)||!Number.isSafeInteger(value)||value<1||value>999999)
      invalid('Invalid option code or value');
    const possible=rows.filter(r=>r.option_code===code);
    const unique=new Set(possible.map(r=>Number(r.group)));
    const line=Object.hasOwn(entry,'line')?entry.line:(options.length===1 && unique.size===1?[...unique][0]:index+1);
    if (!Number.isSafeInteger(line)||line<1||line>5||seen.has(line)) invalid('Invalid option line');
    if (rows.length && !possible.some(r=>Number(r.group)===line && (r.value_choices?.length?
      r.value_choices.includes(value):value>=r.min_value&&value<=r.max_value))) invalid('Option outside table');
    if (!rows.length && (names[code].includes('%%') || code==='VAR_PLUSASPD') && value>100)
      invalid('Unverified option exceeds limit');
    seen.add(line);
    records.push({line,code,value,source,box:profile.key??null,range_source:profile.origin??profile.source??null});
  }
  if (!records.length) invalid('Missing random option values');
  return {records,missing:(profile.required??[]).filter(i=>!seen.has(i)),range_known:rows.length>0};
}

// Construct once using only the site's pinned TW name and effect tables.
// A server function and numeric arguments are the only output for the engine.
export function createOptionAdapter({labels, templates, allowedFunctions, supplements}) {
  const allowed=new Set(allowedFunctions), names=Object.create(null), calls=new Map();
  for (const [code,label] of Object.entries(labels)) {
    const match=/^([A-Za-z_]+)\(((?:[0-9]+,\s*)*)%d(0?)\)$/.exec((templates[code]??'').trim());
    if (!match || !allowed.has(match[1]) || typeof label!=='string' || label.split('%d').length!==2) continue;
    const args=match[2].split(',').slice(0,-1).map(Number);
    if (!args.every(Number.isSafeInteger)) continue;
    names[code]=label;
    calls.set(code,{name:match[1],args,factor:match[3]?10:1});
  }
  if (!calls.size) invalid('Missing pinned TW option tables');

  // itemId, item and boxes are resolved by the host after verifying the slot.
  function describe({itemId,item,boxes},{query='',offset=0,limit=5}={}) {
    const q=compact(query), start=Math.max(0,offset), size=Math.max(1,Math.min(100,limit));
    const sources=optionProfiles(itemId,boxes,supplements).map(profile=>{
      const {rows,key,source_item_id,source_name,need_refine_min,need_refine_max,origin,required}=profile;
      const results=[];
      for (const row of rows) {
        const code=row.option_code, label=names[code]??row.display_preview??code;
        if (!compact(label+code+(aliases[code]??[]).join(' ')).includes(q)) continue;
        results.push({line:Number(row.group),code,label:label.replaceAll('%%','%').replace('%d','N'),
          min:row.min_value,max:row.max_value,choices:row.value_choices??[],supported:calls.has(code)});
      }
      return {key,source_item_id,source_name,need_refine_min,need_refine_max,origin,required,
        profile_available:rows.length>0,total:results.length,options:results.slice(start,start+size)};
    });
    return {random_option_sources:sources,enchant_search_url:enchantSearchURL(item)};
  }

  function prepare({itemId,boxes,refine=0,includeKro=false},spec) {
    if (Object.hasOwn(spec,'random_options') && Object.hasOwn(spec,'confirmed_options'))
      invalid('Duplicate random option fields');
    const options=Object.hasOwn(spec,'random_options')?spec.random_options:spec.confirmed_options;
    if (options===undefined) return {records:[],missing:[],effects:[],warnings:[]};
    if (includeKro || !Number.isSafeInteger(itemId) || itemId<1 || !Number.isSafeInteger(refine) || refine<0)
      invalid('Random options require equipped TW gear');
    if (!Array.isArray(options)||!options.length||options.length>5) invalid('Invalid random options');
    const profiles=optionProfiles(itemId,boxes,supplements);
    const keys=new Set(options.filter(e=>e?.box!==undefined).map(e=>e.box));
    if (keys.size>1 || (!keys.size && profiles.length>1)) invalid('Select one source from get_enchants');
    const profile=keys.size?profiles.find(p=>keys.has(p.key)):profiles[0]??{};
    if (!profile) invalid('Unknown random option source');
    if (refine<(profile.need_refine_min??0) || refine>(profile.need_refine_max??Infinity))
      invalid('Refine outside option source limits');
    const rolls=resolveRolls(options,names,profile);
    const effects=rolls.records.map(row=>{
      const fn=calls.get(row.code);
      row.display=names[row.code].replaceAll('%%','%').replace('%d',String(row.value)).trim();
      return {name:fn.name,args:[...fn.args,row.value*fn.factor]};
    });
    const warnings=[];
    if (!rolls.range_known) warnings.push('裝備適用性與詞條範圍未核實。');
    if (rolls.missing.length) warnings.push('未計入未知的隨機詞條，行號 '+rolls.missing.join('、')+'。');
    return {...rolls,effects,warnings};
  }
  return Object.freeze({describe,prepare});
}

export function createSkillContext(learned, nodes, groups=[]) {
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
  const pointGroups=groups.length?allocateSkillPoints(learned,nodes,groups):[];
  for (const row of pointGroups) if (row.shortfall) missing.push({group:row.group,shortfall:row.shortfall});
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
      point_groups:structuredClone(pointGroups),
      ...(pointGroups.length ? {point_budget:{
        used:pointGroups.reduce((sum,row)=>sum+row.used,0),
        total:pointGroups.reduce((sum,row)=>sum+row.native_cap,0),
        shortfall:pointGroups.reduce((sum,row)=>sum+row.shortfall,0)
      }} : {}),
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

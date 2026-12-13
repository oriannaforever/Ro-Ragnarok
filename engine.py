"""ROItemSearchApp adapter. Native engine owns all game formulas."""
import ast
import copy
import math
import os
import subprocess
import sys
from pathlib import Path
from threading import RLock
from functools import lru_cache

VERSION = '0.5.1-dev'
UPSTREAM_SHA = '28e122903326b24bb718d0b81764013688f114bc'
UPSTREAM = Path(os.getenv('RO_UPSTREAM', Path(__file__).parent / 'upstream')).resolve()
LOCK = RLock()
COMBAT = '_roitemsearch_combat'


def load_slots(source):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'refine_parts' for t in node.targets):
            slots = ast.literal_eval(node.value)
            if isinstance(slots, dict) and '頭上' in slots and '右手(武器)' in slots:
                return slots
    raise RuntimeError('Upstream refine_parts not found; refusing empty equipment slots.')


@lru_cache(maxsize=1)
def revision():
    try:
        return subprocess.check_output(['git','-C',str(UPSTREAM),'rev-parse','HEAD'], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


@lru_cache(maxsize=2)
def load_engine(include_kro=False):
    if not (UPSTREAM / 'ro_core.py').is_file():
        raise RuntimeError('Upstream not installed. Run setup_upstream.py first.')
    if revision() != UPSTREAM_SHA:
        raise RuntimeError('Upstream commit is missing or differs from the pinned revision. Run setup_upstream.py.')
    if str(UPSTREAM) not in sys.path:
        sys.path.insert(0, str(UPSTREAM))
    import ro_core as core
    runtime = core.build_production_core_runtime(UPSTREAM / 'data', include_kro=include_kro)
    slots = load_slots((UPSTREAM / 'ItemSearchApp.py').read_text(encoding='utf-8-sig'))
    return core, runtime, slots


def info(include_kro=False):
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        return {'adapter_version': VERSION, 'core_version': core.RO_CORE_VERSION,
                'include_kro': include_kro, 'slots': slots,
                'stat_fields': core.STAGE21_9_FUNCTION_MAPS.get('stat_fields', {}),
                'item_count': len(rt.data.parsed_items), 'upstream': 'z2911902/ROItemSearchApp',
                'upstream_commit': revision(), 'expected_commit': UPSTREAM_SHA, 'revision_matches': revision() == UPSTREAM_SHA}


def search(query, part=None, limit=20, include_kro=False, offset=0, field_type='裝備', equipped_item_id=None):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return core.stage21_search_equipment_items(rt.data.parsed_items, rt.data.equipment_data,
            query, part_name=part, limit=max(1,min(100,limit)), offset=max(0,offset),
            field_type=field_type, equipped_item_id=equipped_item_id)


def item(item_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        item_id = int(item_id)
        raw = rt.data.parsed_items.get(item_id) or rt.data.parsed_items.get(str(item_id))
        if not raw:
            return None
        summary = core.stage21_get_equipment_item(rt.data.parsed_items, rt.data.equipment_data, item_id)
        return {'item_id':item_id, 'summary':summary, 'name':raw.get('name'),
                'description':raw.get('description', []),
                'effect_script':rt.data.equipment_data.get(item_id, rt.data.equipment_data.get(str(item_id)))}


def skills(query='', job_id=0, limit=30, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return core.search_stage17_damage_skills(rt.data_dir, rt.data.job_dict, job_id=job_id, query=query, limit=max(1,min(100,limit)))


def skill(skill_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return core.stage17_get_skill_row(rt.data_dir, int(skill_id))


def jobs(query='', include_kro=False):
    with LOCK:
        _, rt, _ = load_engine(include_kro)
        q = query.casefold()
        return [{'id':k, 'data':v} for k,v in rt.data.job_dict.items() if q in f'{k} {v}'.casefold()][:100]


def enchant(item_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return core.get_stage13_enchant_item(rt.data_dir, rt.data.parsed_items, int(item_id))


def monsters(query='', limit=30, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        return [r for r in core.stage18_load_monster_presets(rt.data_dir)
                if query.casefold() in f"{r['id']} {r['name']}".casefold()][:max(1,min(100,limit))]


def monster(monster_id, include_kro=False):
    with LOCK:
        core, rt, _ = load_engine(include_kro)
        raw = core.stage18_load_cached_monster_payload(rt.data_dir, int(monster_id))
        if not raw:
            return {'available':False,'monster_id':monster_id,'reason':'No upstream cached monster payload; supply explicit target stats.'}
        return {'available':True,'data':core.stage18_parse_monster_payload(raw)}


def calculate(build, overrides=None, include_kro=False):
    if not isinstance(build, dict):
        raise ValueError('build must be an upstream CharacterBuild JSON object')
    with LOCK:
        core, rt, slots = load_engine(include_kro)
        result = core.calculate_character_build(copy.deepcopy(build), runtime=rt, refine_parts=slots,
                    runtime_overrides=copy.deepcopy(overrides or {}))
        native = result.to_dict()
        # Original effect dict: preserve each value and source; convert tuple keys to rows for JSON.
        effect_dict = getattr(result.effect_result, 'legacy_effect_dict', {}) or {}
        trace = [{'name':k[0], 'unit':k[1], 'entries':v} for k,v in effect_dict.items()]
        return {'adapter_version':VERSION, 'upstream_commit':revision(), 'core_version':core.RO_CORE_VERSION,
                'include_kro':include_kro, 'damage_available':summary(native)['available'],
                'effect_trace':trace, **native}


def resolve_name(value, items):
    if value is None or value == '':
        return ''
    if isinstance(value,bool):
        raise ValueError('Item must be an ID or exact name')
    if isinstance(value,int) or isinstance(value,str) and value.isdecimal():
        data = items.get(int(value)) or items.get(str(value))
        if not data or not data.get('name'):
            raise ValueError(f'Unknown item ID {value}')
        name = data['name']
        # Native input is name, not ID: refuse ambiguous mappings rather than silently selecting wrong item.
        matches = [k for k,v in items.items() if v.get('name') == name]
        if len(matches) != 1:
            raise ValueError(f'ID {value} maps to ambiguous native name {name}: {matches}')
        return name
    if not isinstance(value,str):
        raise ValueError('Item must be an ID or exact name')
    matches = [v['name'] for v in items.values() if v.get('name') == value or v.get('base_name') == value]
    if len(matches) != 1:
        raise ValueError(f'Item name {value!r} is missing or ambiguous; search for exact ID.')
    return matches[0]


def apply_slots(build, changes, items, slots):
    """Whole-slot replacement. Absent cards/notes/refine/grade mean empty/zero, never retained."""
    out = copy.deepcopy(build)
    if not isinstance(changes,dict):
        raise ValueError('equipment must be a mapping of slot names to objects')
    for part, spec in changes.items():
        if part not in slots:
            raise ValueError(f'Unknown slot {part}; inspect engine_info')
        if spec is None:
            spec = {'item':None}
        if not isinstance(spec,dict) or 'item' not in spec:
            raise ValueError(f'{part}: replacement requires item (or null)')
        unknown = set(spec) - {'item','refine','grade','cards','note'}
        if unknown:
            raise ValueError(f'{part}: unknown fields {sorted(unknown)}')
        cards = spec.get('cards', [])
        if not isinstance(cards,list) or len(cards)>4:
            raise ValueError(f'{part}: native core supports at most four card/enchant fields')
        refine = spec.get('refine',0)
        if not isinstance(refine,int) or isinstance(refine,bool) or refine<0:
            raise ValueError(f'{part}: refine must be a nonnegative integer')
        grade = spec.get('grade','N')
        if str(grade).upper() not in {'N','D','C','B','A','0','1','2','3','4'}:
            raise ValueError(f'{part}: invalid native grade')
        if spec['item'] in (None, '') and (cards or refine or str(grade).upper() not in {'N','0'} or spec.get('note')):
            raise ValueError(f'{part}: cannot attach effects to empty slot')
        out.update({part+'_equip':resolve_name(spec['item'],items),part:refine,
                    part+'_階級':grade,part+'_note':spec.get('note','')})
        # Old alternate field is removed; native reads part first.
        out.pop(part+'_refine',None)
        for i in range(1,5):
            out[f'{part}_card{i}'] = resolve_name(cards[i-1],items) if i<=len(cards) else ''
    return out


def prepare_build(native, equipment, include_kro=False):
    with LOCK:
        _, rt, slots = load_engine(include_kro)
        return apply_slots(native, equipment, rt.data.parsed_items, slots)


def summary(result):
    damage = result.get('damage')
    if not isinstance(damage,dict):
        return {'available':False,'warnings':result.get('warnings',[])}
    lo, hi = damage.get('total_damage_min'), damage.get('total_damage')
    if not all(isinstance(n, (int,float)) and not isinstance(n,bool) and math.isfinite(n) for n in (lo,hi)) or not 0 <= lo <= hi:
        return {'available':False,'warnings':[*result.get('warnings',[]),'Native damage range invalid or missing']}
    return {'available':True,'minimum':damage.get('total_damage_min'),'maximum':damage.get('total_damage'),
            'skill':damage.get('skill'),'target':damage.get('monster'), 'base':damage.get('base'),
            'skill_timing':damage.get('skill_timing'),'warnings':result.get('warnings',[])}


def relative(a,b):
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool) and not isinstance(b,bool) and math.isfinite(a) and math.isfinite(b) and a!=0:
        return (b/a-1)*100
    return None


def compare(base, variants, overrides=None, include_kro=False, detailed=False):
    if not 1 <= len(variants) <= 24:
        raise ValueError('Provide 1–24 variants per request.')
    labels = [v['label'] for v in variants]
    if len(set(labels))!=len(labels) or 'baseline' in labels:
        raise ValueError('Variant labels must be unique and not baseline')
    baseline = calculate(base, overrides, include_kro)
    base_summary = summary(baseline)
    rows = []
    for v in variants:
        try:
            build = copy.deepcopy(base)
            build.update(copy.deepcopy(v.get('patch',{})))
            if 'equipment' in v:
                build = prepare_build(build,v['equipment'],include_kro)
            result = calculate(build, overrides, include_kro)
            s = summary(result)
            row = {'label':v['label'], 'summary':s}
            # Only compare the same skill and target; no misleading relative figures.
            if (s.get('available') and base_summary.get('available')
                    and s.get('target') == base_summary.get('target')
                    and (s.get('skill') or {}).get('skill_id') is not None
                    and all((s.get('skill') or {}).get(k)==(base_summary.get('skill') or {}).get(k) for k in ('skill_id','level','attack_element','attack_type'))
                    and all(build.get(k)==base.get(k) for k in ('size','race','class','element','element_lv','def','defc','res','mdef','mdefc','mres','monster_luk','damage_multiplier_percent','damage_reduction'))):
                row['minimum_change_pct'] = relative(base_summary['minimum'],s['minimum'])
                row['maximum_change_pct'] = relative(base_summary['maximum'],s['maximum'])
            else:
                row['comparison_warning'] = 'Damage unavailable or skill/target differs.'
            if detailed: row['result'] = result
        except Exception as exc:
            row = {'label':v['label'],'error':f'{type(exc).__name__}: {exc}'}
        rows.append(row)
    out = {'baseline':base_summary,'variants':rows}
    if detailed: out['baseline_result']=baseline
    return out

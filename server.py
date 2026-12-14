"""MCP interface: no mandatory character, job, target or buff preset."""

import os
from typing import Any
from urllib.parse import urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

import analysis_tools as analysis
import build_tools
import engine
import gateway
import landgris
import worker
from parity import compare_snapshots

FUNCTIONS = worker.TOOLS
origin = os.getenv("RO_ORIGIN", "")
hosts = ["localhost:*", "127.0.0.1:*", "[::1]:*"]
if origin:
    hosts.append(urlsplit(origin).netloc)
security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=hosts,
    allowed_origins=[origin] if origin else [],
)
CALCULATION_STANDARD_INSTRUCTIONS = "RO 台服装备构筑与伤害计算通用规范 V2.0（调用规则）。\n规范仅约束方法，不预设职业、等级、装备、套装、技能、素质、BUFF、目标或施法门槛；具体要求来自本次任务。\n先读取 engine_info（仅明确连线自测才 verify=true），核实同服资料、版本、装备与技能合法性、素质及技能预算、目标及状态；缺少关键输入则确认或明确假设。固定机体换装比较与独立优化构筑分别处理。每套独立优化合法素质、技能、装备、卡片、附魔及联动；按完整机体与真实独立乘区计算边际收益，不机械均衡乘区、不强制套装、不重复计入或计算已达上限的收益。\n大规模搜索先用可解释粗算，保留不同构筑方向、伤害领先和接近实战门槛的候选，不因近似攻速或咏唱提前淘汰；在实际合法候选范围内用 MCP 精算、核查效果来源与面板，发现偏差修正并复查受影响候选。相同外部条件、技能、目标、统计口径才可直接比较；不同技能分别记录，综合评分须明确归一化与权重。区间中点不代表期望值，多段合计不可再乘段数；概率效果、条件增益及覆盖率独立情景或按已验证机制计算。\n实战能力按任务与机制评价攻击速度、咏唱、共延、冷却、命中、资源、生存等，不默认固定门槛；没有可靠机制时不推算 DPS。区分单次伤害、达标、综合排名。明确搜索覆盖与误差、失败及未支持效果；MCP原始值、独立粗算、已确认公式补算、实测与第二引擎验证分别标记，缺数据不当作零，不宣称未证实的全局最优或双引擎验证。保持现有官方查证、授权和工具预算规则。完整规范见 calculation-standard-v2.md。"

mcp = FastMCP(
    "RO 裝備計算器",
    instructions=CALCULATION_STANDARD_INSTRUCTIONS,
    host=os.getenv("HOST", "127.0.0.1"),
    port=int(os.getenv("PORT", "8765")),
    log_level="CRITICAL",
    transport_security=security,
    stateless_http=True,
    json_response=True,
)


def lookup(mode, data, *, equipment=False):
    reply = {
        "source": engine.provenance(mode),
        "available": data is not None
        and (data.get("available", True) if isinstance(data, dict) else bool(data)),
        "result": data,
    }
    # A reference for the client, never evidence that the worker contacted GNJOY.
    if equipment and not mode:
        reply["tw_check"] = {
            "official_url": "https://event.gnjoy.com.tw/Ro/RoItemSearch",
            "status": "not_checked",
        }
    return reply


READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


@worker.register(mcp, READ)
def engine_info(include_kro: bool = False, verify: bool = False) -> dict[str, Any]:
    """Get versions, slot keys, stats and character_features for TW random options and cross-stage skill points. include_kro mixes servers. Only for explicit client tests, verify=true checks one pinned TW item and recomputes physical and magic examples, returning a fresh receipt instead of metadata."""
    if verify:
        if include_kro:
            raise ValueError("The device check requires TW mode")
        return build_tools.device_check()
    return {**engine.info(include_kro), "calculation_standard_version": "2.0"}


@worker.register(mcp, READ)
def search_items(
    query: str,
    part: str | None = None,
    limit: int = 5,
    offset: int = 0,
    field_type: str = "裝備",
    equipped_item_id: int | None = None,
    include_kro: bool = False,
) -> dict[str, Any]:
    """Search pinned equipment previews (裝備 or 卡片). For TW item facts check GNJOY first when browsing is available. No live checks here."""
    page = engine.search(query, part, limit, include_kro, offset, field_type, equipped_item_id)
    reply = lookup(include_kro, page, equipment=True)
    reply["available"] = page["total"] > 0
    return reply


@worker.register(mcp, READ)
def get_item(item_id: int, include_kro: bool = False) -> dict[str, Any]:
    """Read pinned item description and script. For TW check GNJOY first. Only cross-check gaps, access failures or conflicts with third parties. This tool is offline."""
    return lookup(include_kro, engine.item(item_id, include_kro), equipment=True)


@worker.register(mcp, READ)
def get_enchants(
    item_id: int,
    include_kro: bool = False,
    slot_id: int | None = None,
    query: str = "",
    offset: int = 0,
    limit: int = 5,
) -> dict[str, Any]:
    """Get socket enchant entries and paged random option ranges. For TW use tw_check.enchant_search_url to find official notices. A range does not identify the actual roll."""
    table = engine.enchant(item_id, include_kro)
    if include_kro:
        with engine.LOCK:
            core, rt, _ = engine.load_engine(True)
            data = core.get_stage13_lapine_item(rt.data_dir, rt.data.parsed_items, item_id, show_all=True)
            boxes = [
                {k: v for k, v in b.items() if k != "profile"}
                | {"profile_available": bool((b.get("profile") or {}).get("rows"))}
                for b in data["boxes"]
            ]
        search = None
    else:
        boxes, search = engine.state.random_options.describe(item_id, query, offset, limit)
    found = bool(table or boxes)
    table = table or {"item_id": item_id, "slots": []}
    slots = []
    for slot in table["slots"]:
        if slot_id is not None and slot["slot_id"] != slot_id:
            continue
        rows = [v for v in slot["entries"] if query.casefold() in v["name"].casefold()]
        start = max(0, offset)
        slots.append(
            {
                **slot,
                "total": len(rows),
                "offset": start,
                "entries": rows[start : start + max(1, min(limit, 100))],
            }
        )
    reply = lookup(
        include_kro,
        {**table, "slots": slots, "random_option_sources": boxes} if found else None,
        equipment=True,
    )
    if search:
        reply["tw_check"]["enchant_search_url"] = search
    return reply


@worker.register(mcp, READ)
def search_skills(
    query: str = "",
    job_id: int = 0,
    limit: int = 5,
    include_kro: bool = False,
    buffs: bool = False,
    learned: bool = False,
) -> dict[str, Any]:
    """Search attacks. Use learned=true with job_id to find cross-stage skills by client name, ID or code. Use buffs=true for separate BUFF selectors."""
    if learned:
        if not job_id or buffs:
            raise ValueError("Supply job_id and disable buffs for learned skill search")
        return lookup(include_kro, engine.state.learnable(job_id, include_kro, query, limit))
    if buffs:
        return lookup(include_kro, engine.buffs(query, limit, include_kro))
    return lookup(include_kro, engine.skills(query, job_id, limit, include_kro))


@worker.register(mcp, READ)
def get_skill(skill_id: int, include_kro: bool = False) -> dict[str, Any]:
    """Return the complete native skill formula data row."""
    return lookup(include_kro, engine.skill(skill_id, include_kro))


@worker.register(mcp, READ)
def search_jobs(query: str = "", include_kro: bool = False) -> dict[str, Any]:
    """Find native job IDs and metadata."""
    return lookup(include_kro, engine.jobs(query, include_kro))


@worker.register(mcp, READ)
def search_monsters(query: str = "", limit: int = 5, include_kro: bool = False) -> dict[str, Any]:
    """Find monsters in the upstream preset list. Does not imply detailed stats exist."""
    return lookup(include_kro, engine.monsters(query, limit, include_kro))


@worker.register(mcp, READ)
def get_monster(monster_id: int, include_kro: bool = False) -> dict[str, Any]:
    """Read and normalize locally cached upstream monster stats; missing cache is explicit. Does not fetch or invent stats."""
    return lookup(include_kro, engine.monster(monster_id, include_kro))


@worker.register(mcp, READ)
def prepare_build(
    native: dict[str, Any], equipment: dict[str, Any], include_kro: bool = False
) -> dict[str, Any]:
    """Replace whole slots by ID/name or remove with item=null. Include all retained cards, refine, grade and TW random_options like [{"line":2,"text":"攻擊後延遲-3%"}]. A roll has no item ID. Keep its sign and unit. Other slots are preserved."""
    return engine.prepare_build(native, equipment, include_kro)


@worker.register(mcp, READ)
def calculate_build(
    build: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    include_kro: bool = False,
    detailed: bool = False,
) -> dict[str, Any]:
    """Return single-cast damage, timing, warnings and point_budget when available. Later stages may pay for earlier skills. Only shortfall indicates insufficient points. Use detailed=true for effect sources and point_groups. Missing damage is unknown."""
    result = engine.calculate(build, overrides, include_kro)
    if detailed:
        return result
    damage = result.get("damage")
    card = {
        k: result[k]
        for k in (
            "source",
            "core_version",
            "damage_available",
            "warnings",
            "eligibility",
            *engine.state.STATUS,
        )
    }
    card["aspd"] = result["status"].get("aspd", {}).get("value")
    trace = result.get("character_trace", {})
    if "point_budget" in trace:
        card["point_budget"] = trace["point_budget"]
    if trace.get("confirmed_options"):
        card["confirmed_options"] = {
            slot: [{k: row[k] for k in ("line", "code", "value", "display")} for row in entries]
            for slot, entries in trace["confirmed_options"].items()
        }
    card["damage"] = None
    if result["damage_available"]:
        timing = damage.get("skill_timing") or {}
        card["damage"] = {
            k: damage.get(k) for k in ("total_damage_min", "total_damage", "skill", "base", "monster")
        }
        card["damage"]["skill_timing"] = {k: v for k, v in timing.items() if k not in ("raw", "modifiers")}
    return card


@worker.register(mcp, READ)
def compare_builds(
    base: dict[str, Any],
    variants: list[dict[str, Any]],
    overrides: dict[str, Any] | None = None,
    include_kro: bool = False,
    detailed: bool = False,
    max_variants: int = 4,
) -> dict[str, Any]:
    """Compare supplied variants {label,equipment} against base. Default budget 4. Use only the requested alternatives. Set detailed=true for traces."""
    if not 1 <= max_variants <= 24 or len(variants) > max_variants:
        raise ValueError("Narrow the comparison or explicitly set a variant budget up to 24")
    return engine.compare(base, variants, overrides, include_kro, detailed)


@worker.register(mcp, READ)
def compare_engine_snapshots(
    primary: dict[str, Any],
    reference: dict[str, Any],
    fields: list[dict[str, str]],
    tolerance: float = 0.0,
) -> dict[str, Any]:
    """Compare provided independently calculated snapshots using explicit equivalent dotted field paths. Does not call Landgris or verify provenance; caller must verify both represent identical inputs."""
    return compare_snapshots(primary, reference, fields, tolerance)


@worker.register(mcp, READ)
def generate_equipment_candidates(
    slot: str,
    query: str = "",
    offset: int = 0,
    limit: int = 5,
    refine: int = 0,
    grade: str = "N",
    cards: list[int | str] | None = None,
    include_kro: bool = False,
) -> dict[str, Any]:
    """Return one page of candidate slot specs from native search. Caller supplies refine/grade/cards and checks eligibility. Not an exhaustive list unless all pages are collected."""
    return analysis.candidate_page(slot, query, offset, limit, refine, grade, cards, include_kro)


@worker.register(mcp, READ)
def optimize_equipment(
    base: dict[str, Any],
    groups: dict[str, list[dict[str, Any] | None]],
    overrides: dict[str, Any] | None = None,
    include_kro: bool = False,
    top: int = 3,
    objective: str = "maximum",
    max_evaluations: int = 16,
) -> dict[str, Any]:
    """Evaluate Cartesian product of explicit whole-slot candidates (default budget 16), with native set effects. Reports failures/warnings separately. Maximum/minimum/midrange, not DPS. No global-best guarantee."""
    return analysis.optimize(base, groups, overrides, include_kro, top, objective, max_evaluations)


@worker.register(mcp, READ)
def explain_build_difference(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    include_kro: bool = False,
) -> dict[str, Any]:
    """Recompute two native builds and compare original damage breakdown rows and changed effect sources. Does not mislabel rounded native display rows as independent multipliers."""
    return analysis.trace_delta(
        engine.calculate(baseline, overrides, include_kro),
        engine.calculate(candidate, overrides, include_kro),
    )


@worker.register(mcp, READ)
def landgris_status() -> dict[str, Any]:
    """Describe optional secondary Worker availability. Configured is not proof of live availability or matching version."""
    return landgris.status()


@worker.register(mcp, ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True))
def landgris_native_compute(operation: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Send native Landgris ATK/MATK/ASPD input to operator-configured authorized Worker. No automatic conversion; no claim of complete frontend result or verified Worker revision. Payload is transmitted to configured external service."""
    if not os.getenv("LANDGRIS_WORKER_URL"):
        raise ValueError("No authorized Worker configured. Independent validation unavailable.")
    return landgris.compute(operation, payload)


@worker.register(mcp, READ)
def create_character_build(
    job: int | str,
    base_level: int,
    job_level: int,
    stats: dict[str, int],
    equipment: dict[str, Any],
    skill_id: int,
    skill_level: int,
    target: dict[str, Any] | None = None,
    monster_id: int | None = None,
    buff_ids: list[int | str] | None = None,
    native_fields: dict[str, Any] | None = None,
    combat_overrides: dict[str, Any] | None = None,
    include_kro: bool = False,
    learned_skills: dict[str, Any] | None = None,
    buffs: list[dict[str, Any]] | None = None,
    combat_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Supply job ID or exact name, all STR AGI VIT INT DEX LUK POW STA WIS SPL CON CRT, equipment {slot:{item,refine,grade,cards}}, skill ID/level and either cached monster_id or target {size,element,element_lv,race,class,def,defc,res,mdef,mdefc,mres,monster_luk}. Optional learned_skills maps numeric skill ID strings to levels. Use buffs [{id or name, level}] instead of buff_ids for explicit levels. combat_state accepts ap, no_death_bonus, rescue_angel, use_client_supplements. For observed TW non-card rolls use equipment[slot].random_options, a list of exact stat strings or {line,text} records. No enchant item ID is needed. Keep units. Omit uncertain effects. Unconfirmed slot effects go in unresolved_enchants. No custom notes or formulas. Returns build and overrides for calculate_build. No personal presets."""
    return build_tools.create_build(
        job,
        base_level,
        job_level,
        stats,
        equipment,
        skill_id,
        skill_level,
        target,
        monster_id,
        buff_ids,
        native_fields,
        combat_overrides,
        include_kro,
        learned_skills,
        buffs,
        combat_state,
    )


if __name__ == "__main__":
    gateway.serve(mcp)

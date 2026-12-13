"""MCP interface: no mandatory character, job, target or buff preset."""
import os
from typing import Any
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
import engine
import analysis_tools as analysis
import landgris
import build_tools
from parity import compare_snapshots

mcp = FastMCP('RO 裝備計算器', host=os.getenv('HOST','127.0.0.1'), port=int(os.getenv('PORT','8000')), stateless_http=True, json_response=True)
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

@mcp.tool(annotations=READ)
def engine_info(include_kro: bool = False) -> dict:
    """Get native data version, commit, legal slot keys and stat field names. include_kro loads the upstream mixed data mode, not a verified exclusive Korean server."""
    return engine.info(include_kro)

@mcp.tool(annotations=READ)
def search_items(query: str, part: str | None = None, limit: int = 20, offset: int = 0, field_type: str = '裝備', equipped_item_id: int | None = None, include_kro: bool = False) -> Any:
    """Search upstream equipment; use native field_type (e.g. 裝備 or 卡片) and pagination. Search results are previews."""
    return engine.search(query, part, limit, include_kro, offset, field_type, equipped_item_id)

@mcp.tool(annotations=READ)
def get_item(item_id: int, include_kro: bool = False) -> Any:
    """Fetch full original item description and effect script, not just the 320-character search preview."""
    return engine.item(item_id, include_kro)

@mcp.tool(annotations=READ)
def get_enchants(item_id: int, include_kro: bool = False) -> Any:
    """Get upstream enchant table, slots, conditions and entries. Null means no table found, not necessarily no enchant system."""
    return engine.enchant(item_id, include_kro)

@mcp.tool(annotations=READ)
def search_skills(query: str = '', job_id: int = 0, limit: int = 30, include_kro: bool = False) -> Any:
    """Search native skill formulas, elements and hit counts."""
    return engine.skills(query,job_id,limit,include_kro)

@mcp.tool(annotations=READ)
def get_skill(skill_id: int, include_kro: bool = False) -> Any:
    """Return the complete native skill formula data row."""
    return engine.skill(skill_id,include_kro)

@mcp.tool(annotations=READ)
def search_jobs(query: str = '', include_kro: bool = False) -> Any:
    """Find native job IDs and metadata."""
    return engine.jobs(query,include_kro)

@mcp.tool(annotations=READ)
def search_monsters(query: str = '', limit: int = 30, include_kro: bool = False) -> Any:
    """Find monsters in the upstream preset list. Does not imply detailed stats exist."""
    return engine.monsters(query,limit,include_kro)

@mcp.tool(annotations=READ)
def get_monster(monster_id: int, include_kro: bool = False) -> Any:
    """Read and normalize locally cached upstream monster stats; missing cache is explicit. Does not fetch or invent stats."""
    return engine.monster(monster_id,include_kro)

@mcp.tool(annotations=READ)
def prepare_build(native: dict[str,Any], equipment: dict[str,Any], include_kro: bool = False) -> dict:
    """Convert ID/name based whole-slot specs into native CharacterBuild. Example equipment={頭上:{item:400551,refine:12,grade:A,cards:[300915]}}. Replaced slots clear old cards/notes/refine/grade unless explicitly supplied. Other fields are preserved. Use native stat, job, target and skill fields from engine_info or exported build."""
    return engine.prepare_build(native,equipment,include_kro)

@mcp.tool(annotations=READ)
def calculate_build(build: dict[str,Any], overrides: dict[str,Any] | None = None, include_kro: bool = False) -> dict:
    """Run unmodified upstream core. Provide complete CharacterBuild with target stats and skill. Return native damage min/max, timing, breakdown, effects and warnings. A missing damage result is NOT zero damage."""
    return engine.calculate(build,overrides,include_kro)

@mcp.tool(annotations=READ)
def compare_builds(base: dict[str,Any], variants: list[dict[str,Any]], overrides: dict[str,Any] | None = None, include_kro: bool = False, detailed: bool = False) -> dict:
    """Independently calculate 1–24 candidate builds against baseline. Each variant has label and optional native patch and/or whole-slot equipment replacements. Prefer equipment for replacing items. Relative values only for comparable skill/target, never infer missing damage. Set detailed to retrieve full traces."""
    return engine.compare(base,variants,overrides,include_kro,detailed)

@mcp.tool(annotations=READ)
def compare_engine_snapshots(primary: dict[str,Any], reference: dict[str,Any], fields: list[dict[str,str]], tolerance: float = 0.0) -> dict:
    """Compare provided independently calculated snapshots using explicit equivalent dotted field paths. Does not call Landgris or verify provenance; caller must verify both represent identical inputs."""
    return compare_snapshots(primary,reference,fields,tolerance)

@mcp.tool(annotations=READ)
def generate_equipment_candidates(slot: str, query: str = '', offset: int = 0, limit: int = 30, refine: int = 0, grade: str = 'N', cards: list[int | str] | None = None, include_kro: bool = False) -> dict:
    """Return one page of candidate slot specs from native search. Caller supplies refine/grade/cards and checks eligibility. Not an exhaustive list unless all pages are collected."""
    return analysis.candidate_page(slot,query,offset,limit,refine,grade,cards,include_kro)

@mcp.tool(annotations=READ)
def optimize_equipment(base: dict[str,Any], groups: dict[str,list[dict[str,Any] | None]], overrides: dict[str,Any] | None = None, include_kro: bool = False, top: int = 10, objective: str = 'maximum', max_evaluations: int = 256) -> dict:
    """Evaluate Cartesian product of explicit whole-slot candidates (up to 256), with native set effects. Reports failures/warnings separately. Maximum/minimum/midrange, not DPS. No global-best guarantee."""
    return analysis.optimize(base,groups,overrides,include_kro,top,objective,max_evaluations)

@mcp.tool(annotations=READ)
def explain_build_difference(baseline: dict[str,Any], candidate: dict[str,Any], overrides: dict[str,Any] | None = None, include_kro: bool = False) -> dict:
    """Recompute two native builds and compare original damage breakdown rows and changed effect sources. Does not mislabel rounded native display rows as independent multipliers."""
    return analysis.trace_delta(engine.calculate(baseline,overrides,include_kro),engine.calculate(candidate,overrides,include_kro))

@mcp.tool(annotations=READ)
def landgris_status() -> dict:
    """Describe optional secondary Worker availability. Configured is not proof of live availability or matching version."""
    return landgris.status()

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True))
def landgris_native_compute(operation: str, payload: dict[str,Any]) -> dict:
    """Send native Landgris ATK/MATK/ASPD input to operator-configured authorized Worker. No automatic conversion; no claim of complete frontend result or verified Worker revision. Payload is transmitted to configured external service."""
    return landgris.compute(operation,payload)

@mcp.tool(annotations=READ)
def create_character_build(job: int | str, base_level: int, job_level: int, stats: dict[str,int], equipment: dict[str,Any], skill_id: int, skill_level: int, target: dict[str,Any] | None = None, monster_id: int | None = None, buff_ids: list[int | str] | None = None, native_fields: dict[str,Any] | None = None, combat_overrides: dict[str,Any] | None = None, include_kro: bool = False) -> dict:
    """Build a native request using job ID/name, explicit 12 stats, equipment specs, skill ID/level, and target or cached monster. Returns build and overrides for calculate_build. No personal presets."""
    return build_tools.create_build(job,base_level,job_level,stats,equipment,skill_id,skill_level,target,monster_id,buff_ids,native_fields,combat_overrides,include_kro)

if __name__ == '__main__':
    mcp.run(transport='streamable-http')

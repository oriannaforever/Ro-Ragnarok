"""Report deployment prerequisites; never count synthetic adapter tests as native verification."""
import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import engine
from parity import compare_snapshots
from analysis_tools import damage_range

async def mcp_check(url):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    async with streamablehttp_client(url) as streams:
        async with ClientSession(streams[0],streams[1]) as session:
            await session.initialize()
            listed=await session.list_tools()
            names={t.name for t in listed.tools}
            expected={'engine_info','calculate_build','create_character_build','optimize_equipment','landgris_native_compute'}
            if not expected<=names:raise RuntimeError('Missing tools: '+str(expected-names))
            result=await session.call_tool('engine_info',{})
            if result.isError:raise RuntimeError('Live engine_info returned an error')
            return {'tool_count':len(names),'required_present':True}

def run(args):
    results={}
    try:
        info=engine.info()
        if not info['revision_matches']:raise RuntimeError('Pinned revision mismatch')
        if not info['item_count']:raise RuntimeError('Empty upstream database')
        results['native_runtime']={'ok':True,'version':info['core_version'],'item_count':info['item_count'],'commit':info['upstream_commit']}
    except Exception as e:results['native_runtime']={'ok':False,'error':str(e)}
    results['mcp_sdk']={'ok':importlib.util.find_spec('mcp') is not None}
    if args.fixture:
        try:
            fixture=json.loads(args.fixture.read_text(encoding='utf-8-sig'))
            actual=engine.calculate(fixture['build'],fixture.get('overrides'),fixture.get('include_kro',False))
            damage_range(actual)
            if actual['upstream_commit']!=engine.UPSTREAM_SHA:raise RuntimeError('Native revision mismatch')
            if not any(x.get('primary')=='damage.total_damage' for x in fixture['fields']):raise ValueError('Fixture must check max native damage')
            report=compare_snapshots(actual,fixture['reference'],fixture['fields'],fixture.get('tolerance',0))
            results['independent_reference']={'ok':report['all_match'],'report':report,'note':'Reference must be independently captured; provenance not automatically verified.'}
        except Exception as e:results['independent_reference']={'ok':False,'error':str(e)}
    else:results['independent_reference']={'ok':False,'error':'No independently captured reference fixture supplied'}
    if args.mcp_url:
        try:results['live_mcp']={'ok':True,**asyncio.run(mcp_check(args.mcp_url))}
        except Exception as e:results['live_mcp']={'ok':False,'error':str(e)}
    else:results['live_mcp']={'ok':False,'error':'No live MCP endpoint supplied'}
    return {'passed':all(r['ok'] for r in results.values()),'checks':results}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--fixture',type=Path);p.add_argument('--mcp-url');a=p.parse_args()
    report=run(a);print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False));raise SystemExit(0 if report['passed'] else 1)

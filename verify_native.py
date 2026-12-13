"""Deployment gate: run a real exported build against a real recorded reference.
Reference fixture format: {build, overrides?, include_kro?, reference, fields, tolerance?}.
No fabricated golden values are bundled. Missing or non-comparable damage fails the gate.
"""
import argparse
import json
from pathlib import Path
import engine
from parity import compare_snapshots

p=argparse.ArgumentParser()
p.add_argument('fixture',type=Path)
a=p.parse_args()
f=json.loads(a.fixture.read_text(encoding='utf-8-sig'))
actual=engine.calculate(f['build'],f.get('overrides'),f.get('include_kro',False))
if not actual['damage_available']:
    raise SystemExit(f'FAIL: native damage unavailable: {actual.get("warnings")}')
if actual['upstream_commit'] != engine.UPSTREAM_SHA:
    raise SystemExit('FAIL: upstream commit is not the pinned revision')
report=compare_snapshots(actual,f['reference'],f['fields'],f.get('tolerance',0))
print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
raise SystemExit(0 if report['all_match'] else 1)

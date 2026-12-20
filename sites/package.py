"""Generate standalone, SDK-free tool implementations for a private Sites build."""

import ast
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import integrity
import random_options
import character_state
import engine


def site_tools():
    return [
        t
        for t in json.loads((ROOT / "docs/tools.json").read_text(encoding="utf-8"))
        if not t["name"].startswith("landgris_")
    ]


def native_files():
    integrity.verify()
    files = [
        "ItemSearchApp.py",
        "ro_core.py",
        "equipment_slot_rules.py",
        "skill_client_data.py",
        "rune_data.py",
        "LICENSE",
    ]
    files += [
        p.relative_to(integrity.UPSTREAM).as_posix()
        for p in (integrity.UPSTREAM / "data").rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.name not in {"default.txt", "default.json"}
    ]
    hashes = {
        s: hashlib.sha256((integrity.UPSTREAM / s).read_bytes()).hexdigest()
        for s in sorted(files)
    }
    return hashes


def update_metadata(z, hashes):
    info = engine.info()
    manifest = {key: info[key] for key in (
        "adapter_version", "upstream_commit", "core_version", "data_snapshot",
        "data_tree", "data_version", "item_count",
    )}
    manifest["files"] = {
        name: {"sha256": digest, "bytes": (integrity.UPSTREAM / name).stat().st_size}
        for name, digest in hashes.items()
    }
    rules = {
        "buffs": character_state.buff_catalog(),
        "items": {k: character_state.item_buff(k) for k in (character_state.HAT, character_state.RING)},
        "item_terms": character_state.ITEM_TERMS,
    }
    z.writestr("native-lock.json", json.dumps(manifest, indent=2))
    z.writestr("timed-buffs.json", json.dumps(rules, ensure_ascii=False, indent=2))
    for name in ["buffs.mjs", "buffs-test.mjs", "stage-source.mjs", "verify-buffs.mjs"]:
        z.write(ROOT / "sites" / name, name)


def build():
    hashes = native_files()
    digest = hashlib.sha256(
        b"".join(k.encode() + b"\0" + bytes.fromhex(h) for k, h in hashes.items())
    ).hexdigest()
    tools = site_tools()
    names = {t["name"] for t in tools}
    # Copy only the original static functions, without the HTTP registration decorators.
    functions = []
    for func in ast.parse((ROOT / "server.py").read_text()).body:
        if isinstance(func, ast.FunctionDef) and func.name in names | {"lookup"}:
            func.decorator_list = []
            functions.append(ast.unparse(func))
    if len(functions) != len(names) + 1 or len(names) != 17:
        raise RuntimeError("Review tool inventory")
    source = "from typing import Any\nimport engine, build_tools, analysis_tools as analysis\nfrom parity import compare_snapshots\n"
    source += (
        "\n\n".join(functions)
        + "\nTOOLS={f.__name__:f for f in ("
        + ",".join(sorted(names))
        + ")}\n"
    )
    target = ROOT / "dist/RO-Sites-Private.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as z:
        for name in [
            "analysis_tools.py",
            "validation.py",
            "character_state.py",
            "random_options.py",
            "tw_random_options.json",
            "engine.py",
            "build_tools.py",
            "parity.py",
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
            "fixtures/physical.json",
            "fixtures/magic.json",
            "fixtures/replacement.json",
            "fixtures/verification.json",
        ]:
            z.write(ROOT / name, name)
        for name in [
            "prepare.py",
            "invoke.py",
            "bridge.mjs",
            "character.mjs",
            "character-test.mjs",
            "smoke.mjs",
            "gnjoy.mjs",
            "gnjoy-test.mjs",
            "verify.mjs",
            "mcp.mjs",
            "mcp-test.mjs",
            "package.json",
            "package-lock.json",
            "START.md",
        ]:
            z.write(ROOT / "sites" / name, name)
        z.write(ROOT / "plugin/skills/equipment/SKILL.md", "usage.md")
        update_metadata(z, hashes)
        z.writestr("handlers.py", source)
        z.writestr("tools.json", json.dumps(tools, ensure_ascii=False))
        z.writestr("native.sha256", "".join(f"{v}  {k}\n" for k, v in hashes.items()))
        z.writestr(
            "integrity.py",
            (ROOT / "integrity.py").read_text().replace(integrity.TREE_SHA256, digest),
        )
    patch = target.with_name("RO-Sites-P0.zip")
    with ZipFile(patch, "w", compression=ZIP_DEFLATED) as z:
        for name in ["P0.md", "verify.mjs", "gnjoy.mjs", "gnjoy-test.mjs"]:
            z.write(ROOT / "sites" / name, name)
        for name in ["physical", "magic", "replacement", "verification"]:
            path = f"fixtures/{name}.json"
            z.write(ROOT / path, path)
    print(package_update())
    print(target, digest)
    print(patch)


def package_update():
    """Package only site integration files, without bundling upstream or player data."""
    manifest = json.loads((ROOT / "plugin/.codex-plugin/plugin.json").read_text(encoding="utf-8"))
    # The existing Site owns its URL, identity, authentication and access policy.
    # Do not copy the generic .mcp.json placeholder into an in-place update.
    patch = {
        "version": manifest["version"],
        "description": manifest["description"],
        "interface": {
            key: manifest["interface"][key]
            for key in ("shortDescription", "longDescription", "defaultPrompt")
        },
    }
    update = ROOT / "dist" / f"RO-Sites-Plugin-{manifest['version']}.zip"
    update.parent.mkdir(exist_ok=True)
    with ZipFile(update, "w", compression=ZIP_DEFLATED) as z:
        update_metadata(z, native_files())
        for name in ["UPDATE.md", "character.mjs", "verify.mjs"]:
            z.write(ROOT / "sites" / name, name)
        for name in ["physical", "magic", "replacement", "verification"]:
            path = f"fixtures/{name}.json"
            z.write(ROOT / path, path)
        z.writestr("plugin-update.json", json.dumps(patch, ensure_ascii=False, indent=2))
        z.writestr("allowed-functions.json", json.dumps(sorted(random_options.FUNCTIONS)))
        z.write(ROOT / "docs/character.md", "character.md")
        z.write(ROOT / "plugin/skills/equipment/SKILL.md", "usage.md")
        z.writestr("tools.json", json.dumps(site_tools(), ensure_ascii=False))
        z.write(ROOT / "tw_random_options.json", "tw_random_options.json")
        for name in [
            "integrity.py",
            "character_state.py",
            "random_options.py",
            "tw_random_options.json",
            "engine.py",
            "validation.py",
            "build_tools.py",
            "server.py",
            "analysis_tools.py",
        ]:
            z.write(ROOT / name, "reference/" + name)
        for name in ["LICENSE", "THIRD_PARTY_NOTICES.md"]:
            z.write(ROOT / name, name)
    return update


if __name__ == "__main__":
    if sys.argv[1:] == ["--update-only"]:
        print(package_update())
    else:
        build()

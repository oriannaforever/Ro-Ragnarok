// Portable, private test only. Pass the actual authenticated tool dispatcher as call().
// Hash complex native structures without shipping third-party game data.
const canonical = v => {
  if (typeof v === 'number' && !Number.isFinite(v)) throw Error('Nonfinite value');
  if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
  if (v && typeof v === 'object') {
    return '{' + Object.keys(v).sort().map(k => JSON.stringify(k)+':'+canonical(v[k])).join(',') + '}';
  }
  if (v === undefined) throw Error('Missing value');
  return JSON.stringify(v);
};

export async function digest(value) {
  const bytes = new TextEncoder().encode(canonical(value));
  const hash = await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2,'0')).join('');
}

export async function compareCase(output, expected, source) {
  const differences = [];
  if (!output || output.damage_available !== true || output.include_kro !== false ||
      output.upstream_commit !== source.commit || output.core_version !== source.version ||
      output.source?.data_version !== source.data_version || output.source?.data_tree !== source.data_tree) {
    differences.push('source_or_mode');
  }
  const entries = Object.entries(expected);
  if (entries.length !== 31 || !Object.hasOwn(expected,'damage.total_damage_min') ||
      !Object.hasOwn(expected,'damage.total_damage')) throw Error('Incomplete reference');
  let matched = 0;
  for (const [path, ref] of entries) {
    const value = path.split('.').reduce((v,k) => v && Object.hasOwn(v,k) ? v[k] : undefined,output);
    const same = value != null && (ref?.sha256
      ? typeof value === 'object' && await digest(value) === ref.sha256
      : value === ref);
    if (same) matched++;
    else differences.push(path);
  }
  const d = output?.damage;
  return {matched, differences, min:d?.total_damage_min, max:d?.total_damage, hits:d?.skill?.hits};
}

export async function verifySite(call, reference, inputs) {
  // Never send expectations to handlers. Perform a real replacement on the first build.
  const results = {};
  let physical;
  for (const name of ['physical','magic','swapped']) {
    const input = inputs[name === 'swapped' ? 'replacement' : name];
    if (await digest(input) !== reference[name].input_sha256) throw Error('Changed input: ' + name);
    let request;
    if (name === 'swapped') {
      const build = await call('prepare_build', {
        native:physical.build,equipment:structuredClone(input),include_kro:false
      });
      request = {build,overrides:physical.overrides};
    } else {
      request = await call('create_character_build',structuredClone(input));
      if (request.warnings?.length) throw Error('Build warnings: '+name);
      if (name === 'physical') physical = structuredClone(request);
    }
    const result = await call('calculate_build',{
      build:request.build,overrides:request.overrides,detailed:true,include_kro:false
    });
    results[name] = await compareCase(result, reference[name].fields, reference.source);
  }
  return {passed:Object.values(results).every(r => !r.differences.length), results};
}

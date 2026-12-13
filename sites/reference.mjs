// Run from the project root. Reject every input except the independently pinned original results.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {digest} from './verify.mjs';

const read = path => readFileSync(path,'utf8');
const pinned = new Map(read('fixtures/native.sha256').trim().split('\n').map(line => [line.slice(66),line.slice(0,64)]));
const fixture = name => JSON.parse(read('fixtures/'+name+'.json'));
const out = {};
for (const name of ['physical','magic','swapped']) {
  const file = '.private/native/'+name+'.json';
  const bytes = read(file);
  assert.equal(createHash('sha256').update(bytes).digest('hex'),pinned.get(file));
  const row = JSON.parse(bytes);
  assert.equal(row.source.entry,'ro_core.calculate_character_build');
  const {commit,version,data_tree,data_version} = row.source;
  out.source ??= {commit,version,data_tree,data_version};
  assert.deepEqual(out.source,{commit,version,data_tree,data_version});
  const input = fixture(name === 'swapped' ? 'replacement' : name);
  const resolved = name === 'swapped' ? fixture('physical') : input;
  if (name === 'swapped') Object.assign(resolved.equipment,input);
  assert.deepEqual(row.inputs,resolved);
  const fields = {};
  for (const {primary,reference} of row.fields) {
    const value = row.reference[reference];
    assert.ok(value != null);
    fields[primary] = typeof value === 'object' ? {sha256:await digest(value)} : value;
  }
  assert.equal(Object.keys(fields).length,31);
  out[name] = {input_sha256:await digest(input),fields};
}
console.log(JSON.stringify(out,null,2));

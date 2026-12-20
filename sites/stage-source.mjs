// Build-time only. Materialize a new directory, never write to an existing
// server, never pass private requests to the upstream repository.
import {createHash} from 'node:crypto';
import {mkdir, readFile, writeFile, rename, mkdtemp, lstat} from 'node:fs/promises';
import {dirname, join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

export async function stageSource(source, destination) {
  const lock = JSON.parse(await readFile(new URL('./native-lock.json', import.meta.url), 'utf8'));
  if (!/^[a-f0-9]{40}$/.test(lock.upstream_commit)) throw Error('Invalid commit');
  const target = resolve(destination);
  try {
    await lstat(target);
    throw Error('Use a new private staging directory');
  } catch (e) {
    if (e.code !== 'ENOENT') throw e;
  }
  const staging = await mkdtemp(join(dirname(target),'.stage-'));
  for (const [name, {sha256, bytes}] of Object.entries(lock.files)) {
    if (!/^[a-zA-Z0-9_.\/-]+$/.test(name) || name.startsWith('/') || name.split('/').includes('..') ||
        !Number.isSafeInteger(bytes) || bytes < 0 || bytes > 40000000) throw Error('Invalid source entry');
    let data;
    if (source === '--download') {
      const url = 'https://raw.githubusercontent.com/z2911902/ROItemSearchApp/' + lock.upstream_commit + '/' + name;
      const response = await fetch(url,{redirect:'error',signal:AbortSignal.timeout(30000)});
      if (!response.ok) throw Error('Source unavailable: ' + name + ' HTTP ' + response.status);
      const chunks = [];
      let size = 0;
      for await (const chunk of response.body) {
        size += chunk.byteLength;
        if (size > bytes) throw Error('Size mismatch: '+name);
        chunks.push(chunk);
      }
      data = Buffer.concat(chunks);
    } else {
      data = await readFile(join(source, name));
    }
    if (data.length !== bytes || createHash('sha256').update(data).digest('hex') !== sha256)
      throw Error('Unverified source: '+name);
    const out = join(staging, name);
    await mkdir(dirname(out),{recursive:true,mode:0o700});
    await writeFile(out, data, {flag:'wx',mode:0o400});
  }
  await rename(staging, target);
  return {commit:lock.upstream_commit, data_tree:lock.data_tree, files:Object.keys(lock.files).length};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length !== 4) throw Error('node stage-source.mjs <checkout or --download> <new directory>');
  console.log(await stageSource(process.argv[2],process.argv[3]));
}

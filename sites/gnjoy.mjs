// Optional, server-side TW lookup. Only follow an explicit ID search on this exact official page.
// Never run scripts, send credentials, infer API paths, or mutate the calculator's snapshot.
import {parse} from 'parse5';

export const officialURL = 'https://event.gnjoy.com.tw/Ro/RoItemSearch';
const limit = 1024 * 1024;
const skip = new Set(['script','style','template','iframe','noscript','svg','head']);
const attr = (el,k) => el.attrs?.find(a => a.name === k)?.value;
function* walk(el, depth=0) {
  if (depth > 64) throw Error('Unexpected markup');
  if (skip.has(el.tagName) || attr(el,'hidden') !== undefined || attr(el,'aria-hidden') === 'true') return;
  yield el;
  for (const child of el.childNodes || []) yield* walk(child,depth+1);
}
const tags = (el,tag) => [...walk(el)].filter(n => n.tagName === tag);
const content = el => [...walk(el)].map(n => n.tagName === 'br' ? '\n' : n.value ?? '').join('').trim();
const compact = s => s.replace(/\^[\da-f]{6}/gi,'').replace(/\s+/gu,'');
const idHeader = /^(?:(?:道具|裝備|物品|item)[_ -]?)?(?:ID|編號|代碼|序號|No\.?)$/i;
const nameHeader = /^(?:道具|裝備|物品)?名稱$/;
const descHeader = /^(?:道具|裝備|物品)?(?:說明|描述|效果)$/;

function searchURL(document,id) {
  const keys = [];
  for (const form of tags(document,'form')) {
    if ((attr(form,'method') || 'get').toLowerCase() !== 'get') continue;
    const action = new URL(attr(form,'action') || officialURL,officialURL);
    if (action.href !== officialURL) continue;
    for (const el of tags(form,'input')) {
      if (!/^(?:number|search|text)$/i.test(attr(el,'type') || 'text')) continue;
      const key = attr(el,'name') || '';
      if (!/^[a-z][a-z0-9_]{0,39}$/i.test(key) || attr(el,'disabled') !== undefined) continue;
      const labels = [key,attr(el,'placeholder'),attr(el,'aria-label')];
      if (labels.some(l => l && idHeader.test(l.trim()))) keys.push(key);
    }
  }
  if (keys.length !== 1) return null;
  const target = new URL(officialURL);
  target.searchParams.set(keys[0],String(id));
  return target.href;
}

function records(doc,id) {
  const rows = [];
  for (const table of tags(doc,'table')) {
    const headers = tags(table,'th').map(el => compact(content(el)));
    const indexes = [idHeader,nameHeader,descHeader].map(test => headers.findIndex(h => test.test(h)));
    if (indexes.includes(-1)) continue;
    for (const row of tags(table,'tr')) {
      const cells = (row.childNodes || []).filter(el => el.tagName === 'td');
      if (cells.length !== headers.length || cells.some(el => attr(el,'colspan') || attr(el,'rowspan'))) continue;
      const [number,name,description] = indexes.map(i => content(cells[i]));
      if (number !== String(id) || !name || !description || name.length > 100 || description.length > 4096) continue;
      rows.push({item_id:id,name,description});
    }
  }
  return rows;
}

async function loadPage(url,signal) {
  const response = await fetch(url,{
    method:'GET',redirect:'error',credentials:'omit',referrerPolicy:'no-referrer',
    signal,headers:{Accept:'text/html','Cache-Control':'no-cache'}
  });
  if (response.status !== 200 || response.redirected || (response.url && response.url !== url) ||
      !/^text\/html(?:\s*;|$)/i.test(response.headers.get('content-type') || '') ||
      Number(response.headers.get('content-length')) > limit || !response.body) {
    await response.body?.cancel();
    throw Error('Official page unavailable');
  }
  const decoder = new TextDecoder('utf-8',{fatal:true});
  let size = 0, html = '';
  for await (const chunk of response.body) {
    if ((size += chunk.byteLength) > limit) throw Error('Oversized page');
    html += decoder.decode(chunk,{stream:true});
  }
  return parse(html + decoder.decode());
}

// The local result is for comparison only, never forwarded in the HTTP request.
export async function checkTwItem(itemId,local) {
  const result = {official_url:officialURL};
  if (!Number.isSafeInteger(itemId) || itemId <= 0 || itemId > 2147483647) {
    return {...result,status:'invalid_id'};
  }
  try {
    const signal = AbortSignal.timeout(4000);
    const doc = await loadPage(officialURL,signal);
    let hits = records(doc,itemId);
    if (!hits.length) {
      const target = searchURL(doc,itemId);
      if (!target) return {...result,status:'unsupported_page'};
      hits = records(await loadPage(target,signal),itemId);
    }
    if (hits.length !== 1) return {...result,status:hits.length ? 'ambiguous' : 'unconfirmed'};
    const [official] = hits;
    const checked = {...result,checked_at:new Date().toISOString(),official};
    if (!local) return {...checked,status:'official_only'};
    if (local.item_id !== itemId || typeof local.name !== 'string' ||
        !Array.isArray(local.description) || !local.description.length) {
      return {...checked,status:'incomplete_local'};
    }
    const differences = [];
    if (compact(official.name) !== compact(local.name)) differences.push('name');
    if (compact(official.description) !== compact(local.description.join('\n'))) differences.push('description');
    return {...checked,status:differences.length ? 'text_differs' : 'text_match',differences};
  } catch {
    return {...result,status:'unavailable'};
  }
}

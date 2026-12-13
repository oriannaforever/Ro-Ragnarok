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

class AccessDenied extends Error {}

async function loadPage(url,signal,onlyHead=false) {
  const response = await fetch(url,{
    method:'GET',redirect:'error',credentials:'omit',referrerPolicy:'no-referrer',
    signal,headers:{Accept:'text/html','Cache-Control':'no-cache'}
  });
  if (response.status !== 200 || response.redirected || (response.url && response.url !== url) ||
      !/^text\/html(?:\s*;|$)/i.test(response.headers.get('content-type') || '') ||
      (!onlyHead && Number(response.headers.get('content-length')) > limit) || !response.body) {
    await response.body?.cancel();
    if (response.status === 403) throw new AccessDenied();
    throw Error('Page unavailable');
  }
  const decoder = new TextDecoder('utf-8',{fatal:true});
  let size = 0, html = '';
  for await (const chunk of response.body) {
    if ((size += chunk.byteLength) > limit) throw Error('Oversized page');
    html += decoder.decode(chunk,{stream:true});
    if (onlyHead) {
      const end = html.indexOf('</head>');
      if (end >= 0 && end < 128 * 1024) return parse(html.slice(0,end+7));
      if (size > 128 * 1024) throw Error('Oversized metadata');
    }
  }
  if (onlyHead) throw Error('Incomplete metadata');
  return parse(html + decoder.decode());
}

// The local result is for comparison only, never forwarded in the HTTP request.
async function checkOfficial(itemId,local,signal) {
  const result = {official_url:officialURL};
  if (!Number.isSafeInteger(itemId) || itemId <= 0 || itemId > 2147483647) {
    return {...result,status:'invalid_id'};
  }
  try {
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
  } catch (error) {
    return {...result,status:error instanceof AccessDenied ? 'access_denied' : 'unavailable'};
  }
}

// One public link preview only. No API, search, cookies, page scripts or persisted descriptions.
async function checkReference(itemId,local,signal) {
  const url = 'https://ragnaplace.com/zh-t/ro/tw/item/' + itemId;
  const source = {provider:'RagnaPlace',region:'twRO',url};
  try {
    const page = await loadPage(url,signal,true);
    const head = page.childNodes.find(n => n.tagName === 'html').childNodes.find(n => n.tagName === 'head');
    const unique = (tag,key,value,field) => {
      const found = head.childNodes.filter(n => n.tagName === tag && attr(n,key) === value);
      return found.length === 1 ? attr(found[0],field) : undefined;
    };
    const title = unique('meta','property','og:title','content');
    const suffix = ' (' + itemId + ') · 物品 / twRO - RagnaPlace';
    if (unique('link','rel','canonical','href') !== url || !title?.endsWith(suffix)) {
      return {...source,status:'unconfirmed'};
    }
    const name = title.slice(0,-suffix.length).trim();
    if (!name || name.length > 100) return {...source,status:'unconfirmed'};
    const checked = {...source,checked_at:new Date().toISOString(),item_id:itemId,name};
    if (!local || local.item_id !== itemId) return {...checked,status:'reference_only'};
    const summary = unique('meta','property','og:description','content');
    const nameMatch = typeof local.name === 'string' && compact(name) === compact(local.name);
    const comparable = summary && summary.length <= 4096 &&
      Array.isArray(local.description) && local.description.length && compact(summary);
    // A preview can be truncated, so a mismatch only signals a need for review.
    const summaryMatch = comparable ? compact(summary) === compact(local.description.join('\n')) : null;
    return {...checked,status:nameMatch && summaryMatch ? 'preview_match' : 'needs_review',
      name_match:nameMatch,summary_match:summaryMatch};
  } catch {
    return {...source,status:'unavailable'};
  }
}

export async function checkTwItem(itemId,local,{enableRagnaPlace=false}={}) {
  const signal = AbortSignal.timeout(4000);
  const primary = await checkOfficial(itemId,local,enableRagnaPlace === true ? AbortSignal.timeout(2600) : signal);
  if (enableRagnaPlace !== true || signal.aborted ||
      ['invalid_id','text_match','official_only'].includes(primary.status)) return primary;
  return {...primary,reference:await checkReference(itemId,local,signal)};
}

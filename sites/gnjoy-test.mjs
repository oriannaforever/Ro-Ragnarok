// Synthetic markup exercises the parser only. These cases cannot prove live website access.
import test from 'node:test';
import assert from 'node:assert/strict';
import {checkTwItem, officialURL} from './gnjoy.mjs';

const item = {item_id:600030,name:'測試 [1]',description:['^123456測試 +2']};
const form = '<form method="GET"><input name="itemId"></form>';
function row(id=600030,desc='測試 +2') {
  return '<table><tr><th>道具編號</th><th>物品名稱</th><th>說明</th></tr><tr><td>'+id+
    '</td><td>測試 [1]</td><td>'+desc+'</td></tr></table>';
}
function html(value) {
  return new Response(value,{headers:{'content-type':'text/html; charset=UTF-8'}});
}

test('only the official form and numeric ID are sent, with no credentials',async t => {
  const seen = [];
  t.mock.method(globalThis,'fetch',async (url,options) => {
    seen.push([url,options.credentials,options.redirect,options.method]);
    return html(url===officialURL ? form : row());
  });
  assert.equal((await checkTwItem(600030,item)).status,'text_match');
  assert.deepEqual(seen, [officialURL,officialURL+'?itemId=600030'].map(u=>[u,'omit','error','GET']));
});

test('no request for arbitrary inputs, no alternate URLs and no executable content',async t => {
  let calls = 0;
  t.mock.method(globalThis,'fetch',async () => {
    calls++;
    return html('<form action="https://invalid.example/"><input name="itemId"></form>'+
      '<form method="post"><input name="itemId"></form><script>'+row()+'</script>');
  });
  for (const id of [0,-1,1.5,NaN,{},'600030&url=x']) assert.equal((await checkTwItem(id,item)).status,'invalid_id');
  assert.equal((await checkTwItem(600030,item)).status,'unsupported_page');
  assert.equal(calls,1);
});

test('text differences, unknown items, wrong ID, ambiguous data, bad responses',async t => {
  const queue = [html(row(600030,'測試 +3')),html(row()),html(row(10)),html(row()+row()),
    new Response('',{status:403}),html('x'.repeat(1048577)),new Response('login')];
  t.mock.method(globalThis,'fetch',async () => queue.shift());
  const changed = await checkTwItem(600030,item);
  assert.equal(changed.status,'text_differs');
  assert.deepEqual(changed.differences,['description']);
  assert.deepEqual(item.description,['^123456測試 +2']);
  assert.equal((await checkTwItem(600030,null)).status,'official_only');
  for (const expected of ['unsupported_page','ambiguous','unavailable','unavailable','unavailable']) {
    const result = await checkTwItem(600030,item);
    assert.equal(result.status,expected);
    assert(!result.official && !result.checked_at);
  }
});

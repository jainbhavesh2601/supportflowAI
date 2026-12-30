async function main() {
  if (process.env.SUPPORTFLOW_BROWSER_TEST !== '1') throw Error('Set SUPPORTFLOW_BROWSER_TEST=1 only for a disposable test database');
  const app = process.env.SUPPORTFLOW_BROWSER_APP || 'http://127.0.0.1:18765/';
  const debug = process.env.SUPPORTFLOW_BROWSER_DEBUG || 'http://127.0.0.1:18766';
  if (!/^http:\/\/127\.0\.0\.1:\d+\/$/.test(app) || !/^http:\/\/127\.0\.0\.1:\d+$/.test(debug)) throw Error('Only local test URLs are allowed');
  const tabs = await (await fetch(debug + '/json')).json();
  const tab = tabs.find(t => t.type === 'page' && t.url === app);
  if (!tab) throw new Error('Demo tab not found');
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let id = 0; const pending = new Map();
  ws.onmessage = ({data}) => { const msg = JSON.parse(data); if (msg.id && pending.has(msg.id)) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.reject(Error(msg.error.message)) : p.resolve(msg.result); } };
  function send(method, params = {}) { return new Promise((resolve, reject) => { const key = ++id; pending.set(key, {resolve, reject}); ws.send(JSON.stringify({id:key,method,params})); }); }
  async function evaluate(expression) { const r = await send('Runtime.evaluate', {expression, awaitPromise:true, returnByValue:true}); if (r.exceptionDetails) throw Error(r.exceptionDetails.text); return r.result.value; }
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {width:1280,height:900,deviceScaleFactor:1,mobile:false});
  const result = await evaluate(`(async () => {
    const wait = async (fn) => { for(let i=0;i<120;i++){ if(fn()) return; await new Promise(r=>setTimeout(r,100)); } throw Error('Timed out: '+document.querySelector('#message').textContent); };
    const fill = (form, name, value) => form.elements.namedItem(name).value = value;
    const register = document.querySelector('#register');
    const email = 'browser-' + crypto.randomUUID() + '@example.test'; const password = 'Test-' + crypto.randomUUID();
    fill(register,'organization','Synthetic browser test'); fill(register,'email',email); fill(register,'password',password);
    register.requestSubmit(); await wait(() => document.querySelector('#message').textContent.includes('Organization created'));
    const login = document.querySelector('#login'); fill(login,'email',email); fill(login,'password',password);
    login.requestSubmit(); await wait(() => !document.querySelector('#workspace').hidden && document.querySelector('#page-info').textContent.includes('of'));
    const ticket = document.querySelector('#ticket-form'); fill(ticket,'title','<img src=x onerror=alert(1)>'); fill(ticket,'description','A synthetic support request.');
    ticket.requestSubmit(); await wait(() => document.querySelector('#message').textContent === 'Ticket created.');
    if(document.querySelector('#ticket-list img')) throw Error('Ticket content was rendered as HTML');
    if(!document.querySelector('#selected-title').textContent.includes('<img')) throw Error('Selected ticket missing');
    const realFetch = window.fetch; let reviewStatus = 'awaiting_review';
    window.fetch = (url, options = {}) => {
      const json = (value) => Promise.resolve(new Response(JSON.stringify(value), {status:200,headers:{'Content-Type':'application/json'}}));
      if(url === '/api/v1/documents' && options.method === 'POST') return json({id:'test-doc',filename:'manual.txt',status:'queued'});
      if(url === '/api/v1/documents/test-doc') return json({id:'test-doc',filename:'manual.txt',status:'ready'});
      if(url.endsWith('/analyses')) {
        if(options.method === 'POST') return json({id:'test-analysis',status:'queued'});
        return json([{id:'test-analysis',status:'complete',category:'account',priority:'low',sentiment:'neutral',summary:'<img src=x onerror=alert(1)>'}]);
      }
      if(url.includes('/workflows')) {
        if(url.endsWith('/review')) { reviewStatus='approved'; return json({status:reviewStatus}); }
        if(options.method === 'POST') return json({id:'test-workflow',status:'queued'});
        return json([{id:'test-workflow',status:reviewStatus,escalated:false,generated_answer:'Check the manual.',citations:[{filename:'manual.txt',page:1,position:0,excerpt:'The cited source text.'}]}]);
      }
      return realFetch(url, options);
    };
    document.querySelector('#start-analysis').click(); await wait(() => document.querySelector('#analyses').textContent.includes('Category: account'));
    if(document.querySelector('#analyses img')) throw Error('Analysis content was rendered as HTML');
    const input = document.querySelector('#upload input[type=file]'); const files = new DataTransfer(); files.items.add(new File(['test'], 'manual.txt', {type:'text/plain'})); input.files = files.files;
    document.querySelector('#upload').requestSubmit(); await wait(() => document.querySelector('#document-status').textContent.includes('queued'));
    document.querySelector('#refresh-document').click(); await wait(() => document.querySelector('#document-status').textContent.includes('ready'));
    document.querySelector('#start-workflow').click(); await wait(() => document.querySelector('#workflows').textContent.includes('manual.txt, page 1'));
    if(!document.querySelector('#workflows details').textContent.includes('The cited source text.')) throw Error('Source excerpt missing');
    const approve = [...document.querySelectorAll('#workflows button')].find(b => b.textContent === 'Approve draft'); if(!approve) throw Error('Review controls missing'); approve.click();
    await wait(() => document.querySelector('#message').textContent.includes('Draft approved.'));
    if(!document.querySelector('#workflows').textContent.includes('approved')) throw Error('Review status missing');
    window.fetch = realFetch;
    document.querySelector('#ticket-status').value = 'closed'; document.querySelector('#save-status').click();
    await wait(() => document.querySelector('#message').textContent === 'Ticket updated.');
    document.querySelector('#logout').click();
    await wait(() => document.querySelector('#message').textContent === 'Signed out from all sessions.');
    if(!document.querySelector('#workspace').hidden || document.querySelector('#ticket-list').textContent) throw Error('Sign out did not clear workspace');
    fill(login,'email',email); fill(login,'password',password); login.requestSubmit();
    await wait(() => !document.querySelector('#workspace').hidden && document.querySelector('#ticket-list').textContent.includes('<img'));
    window.fetch = (url, options) => url === '/api/v1/auth/logout' ? Promise.resolve(new Response('', {status:503})) : realFetch(url, options);
    document.querySelector('#logout').click();
    await wait(() => document.querySelector('#message').textContent.includes('server-side revocation failed'));
    if(!document.querySelector('#workspace').hidden || document.querySelector('#ticket-list').textContent) throw Error('Failed logout did not clear workspace');
    window.fetch = realFetch;
    return 'PASS: real registration, login, ticket, safe rendering, status update, logout; simulated analysis, workflow, and failed logout UI';
  })()`);
  console.log(result); ws.close();
}
main().catch(error => { console.error(error); process.exit(1); });

// Run only against the disposable stack documented in the phase report.
async function main() {
  if (process.env.SUPPORTFLOW_BROWSER_TEST !== "1") throw Error("Use only a disposable test database");
  const app = process.env.SUPPORTFLOW_BROWSER_APP || "http://127.0.0.1:18777/";
  const debug = process.env.SUPPORTFLOW_BROWSER_DEBUG || "http://127.0.0.1:18778";
  if (!/^http:\/\/127\.0\.0\.1:\d+\/$/.test(app) || !/^http:\/\/127\.0\.0\.1:\d+$/.test(debug)) throw Error("Only local test URLs are allowed");
  let tab;
  for (let attempt = 0; attempt < 40 && !tab; attempt++) {
    try {
      const tabs = await (await fetch(`${debug}/json`)).json();
      tab = tabs.find((item) => item.type === "page" && item.url === app);
    } catch {
      // The isolated browser may still be starting.
    }
    if (!tab) await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (!tab) throw Error("Demo tab not found");
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = ({ data }) => {
    const response = JSON.parse(data);
    if (response.id && pending.has(response.id)) {
      const call = pending.get(response.id);
      pending.delete(response.id);
      response.error ? call.reject(Error(response.error.message)) : call.resolve(response.result);
    }
  };
  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const key = ++id;
      pending.set(key, { resolve, reject });
      ws.send(JSON.stringify({ id: key, method, params }));
    });
  }
  let ready = false;
  for (let attempt = 0; attempt < 80 && !ready; attempt++) {
    const check = await send("Runtime.evaluate", {
      expression: "document.readyState === 'complete' && !!document.querySelector('#register') && typeof crypto.randomUUID === 'function'",
      returnByValue: true,
    });
    ready = check.result.value === true;
    if (!ready) await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (!ready) throw Error("Demo page did not become ready");
  const libraryOnly = process.env.SUPPORTFLOW_LIBRARY_ONLY === "1";
  const expression = `(async () => {
    const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
    const text = selector => document.querySelector(selector).textContent;
    const wait = async (predicate, timeout = 20000) => {
      const deadline = Date.now() + timeout;
      while (Date.now() < deadline) {
        if (predicate()) return;
        if (document.querySelector('#message').classList.contains('error')) throw Error(text('#message'));
        await delay(250);
      }
      throw Error('Timed out: ' + text('#message'));
    };
    const fill = (form, name, value) => form.elements.namedItem(name).value = value;
    const register = document.querySelector('#register');
    const email = 'live-' + crypto.randomUUID() + '@example.test';
    const password = 'Test-' + crypto.randomUUID();
    fill(register, 'organization', 'Synthetic live acceptance'); fill(register, 'email', email); fill(register, 'password', password);
    register.requestSubmit(); await wait(() => text('#message').includes('Organization created'));
    const login = document.querySelector('#login'); fill(login, 'email', email); fill(login, 'password', password);
    login.requestSubmit(); await wait(() => !document.querySelector('#workspace').hidden && text('#page-info').includes('of'));
    const ticket = document.querySelector('#ticket-form');
    fill(ticket, 'title', 'How can I reset my password?');
    fill(ticket, 'description', 'I need the steps to reset my account password.');
    ticket.requestSubmit(); await wait(() => text('#message') === 'Ticket created.');
    const input = document.querySelector('#upload input[type=file]'); const files = new DataTransfer();
    files.items.add(new File(['To reset your account password, select Forgot password on the sign-in page. Enter your account email and follow the reset link sent to your inbox.'], 'reset-guide.txt', {type:'text/plain'}));
    input.files = files.files; document.querySelector('#upload').requestSubmit();
    await wait(() => text('#message') === 'Document queued for ingestion.');
    const ingestionDeadline = Date.now() + 180000;
    while (!text('#document-status').includes(': ready')) {
      if (Date.now() > ingestionDeadline || text('#document-status').includes(': failed')) throw Error('Document ingestion did not succeed: ' + text('#document-status'));
      document.querySelector('#refresh-document').click(); await delay(3000);
      if (document.querySelector('#message').classList.contains('error')) throw Error(text('#message'));
    }
    await wait(() => text('#document-list').includes('reset-guide.txt') && text('#document-list').includes('ready'));
    const filter = document.querySelector('#document-filter');
    filter.value = 'failed'; filter.dispatchEvent(new Event('change', {bubbles:true}));
    await wait(() => text('#document-list').includes('No documents'));
    filter.value = 'ready'; filter.dispatchEvent(new Event('change', {bubbles:true}));
    await wait(() => text('#document-list').includes('reset-guide.txt'));
    if (!${libraryOnly}) {
      document.querySelector('#start-workflow').click(); await wait(() => text('#message').includes('Draft queued.'));
      const workflowDeadline = Date.now() + 300000;
      while (!text('#workflows').includes('awaiting review')) {
        if (Date.now() > workflowDeadline || text('#workflows').includes('Draft · failed')) throw Error('Workflow did not succeed: ' + text('#workflows'));
        document.querySelector('#refresh-workflows').click(); await delay(3000);
        if (document.querySelector('#message').classList.contains('error')) throw Error(text('#message'));
      }
      const workflows = document.querySelector('#workflows');
      if (!workflows.textContent.includes('reset-guide.txt, page 1')) throw Error('Citation missing');
      if (!workflows.textContent.includes('Forgot password')) throw Error('Source excerpt missing');
      const approve = [...workflows.querySelectorAll('button')].find(button => button.textContent === 'Approve draft');
      if (!approve) throw Error('Approval control missing');
      approve.click(); await wait(() => text('#message').includes('Draft approved.'));
      if (!workflows.textContent.includes('approved')) throw Error('Approval status missing');
    }
    document.querySelector('#logout').click();
    await wait(() => text('#message') === 'Signed out from all sessions.');
    if (!document.querySelector('#workspace').hidden) throw Error('Sign out failed');
    fill(login, 'email', email); fill(login, 'password', password); login.requestSubmit();
    await wait(() => text('#document-list').includes('reset-guide.txt'));
    document.querySelector('#logout').click(); await wait(() => text('#message') === 'Signed out from all sessions.');
    return ${libraryOnly} ? 'PASS: browser registration, ticket, real ingestion, document filters, persistence, and logout' : 'PASS: browser registration, ticket, persistent document library, real ingestion, cited Ollama draft, human approval, and logout';
  })()`;
  const result = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  console.log(result.result.value);
  ws.close();
}
main().catch((error) => { console.error(error); process.exit(1); });

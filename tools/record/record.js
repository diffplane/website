// Record Diffplane UI clips from the demo stack (localhost:8090).
//   node record.js <clip> <outdir>
// Frames come from the Chrome screencast (JPEG q=95, one per repaint, with
// timestamps), so stills cost nothing and motion keeps its real timing; ffmpeg then
// encodes them to an animated GIF (through an intermediate MP4 that is not kept).
const { chromium } = require('@playwright/test');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const BASE = process.env.BASE || 'http://localhost:8090';
const W = 1440, H = 900;
const THEME = process.env.THEME || 'light';

// The DEVELOPMENT banner is a warning for local stacks, not part of the product: hidden
// in every clip except the one about it.
const HIDE_BANNER = process.argv[2] === 'dev-mode' ? '' : '.environment-banner{display:none!important}';
const STACK = path.join(__dirname, 'stack.sh');

// A visible cursor (headless Chrome draws none) and a ripple on each click.
const CURSOR = `
(() => {
  const install = () => {
    if (document.getElementById('__rec_cursor')) return;
    const st = document.createElement('style');
    st.textContent = \`
      ${HIDE_BANNER}
      #__rec_cursor{position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;pointer-events:none;
        transform:translate(-3px,-2px);transition:transform 60ms linear;filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
      .__rec_ripple{position:fixed;z-index:2147483646;pointer-events:none;width:36px;height:36px;margin:-18px 0 0 -18px;
        border-radius:50%;background:rgba(79,70,229,.35);border:2px solid rgba(79,70,229,.8);animation:__rr .55s ease-out forwards}
      @keyframes __rr{from{transform:scale(.3);opacity:1}to{transform:scale(1.5);opacity:0}}\`;
    document.head.appendChild(st);
    const c = document.createElement('div');
    c.id = '__rec_cursor';
    c.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2l14 9.5-6.2 1.3L8 19z" fill="#111827" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.body.appendChild(c);
    const pos = window.__recPos || { x: ${W / 2}, y: ${H / 2} };
    c.style.left = pos.x + 'px'; c.style.top = pos.y + 'px';
    document.addEventListener('mousemove', e => { window.__recPos = { x: e.clientX, y: e.clientY };
      c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
    document.addEventListener('mousedown', e => { const r = document.createElement('div'); r.className = '__rec_ripple';
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.body.appendChild(r);
      setTimeout(() => r.remove(), 600); }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install); else install();
})();`;

async function setup(outdir, clip) {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1,
    colorScheme: THEME === 'dark' ? 'dark' : 'light' });
  await context.addInitScript(CURSOR);
  await context.addInitScript(t => { try { localStorage.setItem('theme', t); } catch (e) {} }, THEME);
  const page = await context.newPage();
  page.on('dialog', d => d.accept());           // confirm()/alert() of Approve/Reject
  const frames = [];
  const dir = path.join(outdir, `.frames-${clip}`);
  fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
  const cdp = await context.newCDPSession(page);
  let recording = false;
  cdp.on('Page.screencastFrame', async f => {
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
    if (!recording) return;
    const file = path.join(dir, `${String(frames.length).padStart(5, '0')}.jpg`);
    fs.writeFileSync(file, Buffer.from(f.data, 'base64'));
    frames.push({ file, t: f.metadata.timestamp });
  });
  let mouse = { x: W / 2, y: H / 2 };
  const R = {
    page, browser,
    async start() {
      await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 95, maxWidth: W, maxHeight: H, everyNthFrame: 1 });
      recording = true;
    },
    async stop() {
      // Keep the last frame on screen for a moment.
      await page.waitForTimeout(300);
      recording = false;
      await cdp.send('Page.stopScreencast').catch(() => {});
      await browser.close();
      return { frames, dir };
    },
    wait: ms => page.waitForTimeout(ms),
    async moveTo(target, opts = {}) {
      const loc = typeof target === 'string' ? page.locator(target).first() : target;
      await loc.scrollIntoViewIfNeeded();
      const b = await loc.boundingBox();
      const x = b.x + (opts.dx ?? b.width / 2), y = b.y + (opts.dy ?? b.height / 2);
      const steps = Math.max(12, Math.round(Math.hypot(x - mouse.x, y - mouse.y) / 18));
      // ease-in-out
      for (let i = 1; i <= steps; i++) {
        const k = i / steps, e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
        await page.mouse.move(mouse.x + (x - mouse.x) * e, mouse.y + (y - mouse.y) * e);
        await page.waitForTimeout(12);
      }
      mouse = { x, y };
      return loc;
    },
    async click(target, opts = {}) {
      await R.moveTo(target, opts);
      await page.waitForTimeout(opts.pause ?? 220);
      await page.mouse.down(); await page.waitForTimeout(70); await page.mouse.up();
      await page.waitForTimeout(opts.after ?? 700);
    },
    async type(target, text, delay = 55) {
      await R.click(target, { after: 150 });
      await page.keyboard.type(text, { delay });
    },
    // A caption at the bottom of the frame, saying what is happening. null hides it.
    async caption(text, ms = 0) {
      await page.evaluate(t => {
        let el = document.getElementById('__rec_caption');
        if (!el) {
          el = document.createElement('div'); el.id = '__rec_caption';
          el.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);z-index:2147483645;' +
            'max-width:1100px;padding:12px 22px;border-radius:12px;background:rgba(15,23,42,.88);color:#f8fafc;' +
            'font:600 19px/1.35 Inter,system-ui,sans-serif;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.3);' +
            'transition:opacity .25s;pointer-events:none';
          document.body.appendChild(el);
        }
        el.style.opacity = t ? '1' : '0';
        if (t) el.textContent = t;
      }, text);
      if (ms) await page.waitForTimeout(ms);
    },
    // A statement run in the recording stack's database (as its superuser): for the
    // clips that show what Diffplane does when someone edits the database directly.
    sql(statement) {
      return execFileSync(STACK, ['exec', '-T', 'db', 'psql', '-U', 'diffplane', '-d', 'diffplane', '-tAc', statement],
                          { encoding: 'utf8' }).trim();
    },
    async scroll(dy, steps = 20) {
      for (let i = 0; i < steps; i++) { await page.mouse.wheel(0, dy / steps); await page.waitForTimeout(16); }
      await page.waitForTimeout(400);
    },
  };
  return R;
}

async function login(R, user = 'admin', pass = 'adminpass', show = true) {
  const { page } = R;
  await page.goto(BASE + '/');
  await page.waitForSelector('#login-screen', { state: 'visible' });
  if (show) await R.start();
  await R.wait(500);
  await R.type('#username', user);
  await R.type('#password', pass, 35);
  await R.click('#login-form button[type="submit"]', { after: 300 });
  await page.waitForSelector('#main-app', { state: 'visible' });
  await R.wait(1400);
}

async function quietLogin(R, user, pass) {
  await login(R, user, pass, false);
  await R.start();
  await R.wait(500);
}

// A terminal clip: replays terminal/<name>.json (recorded by terminal/capture.py, so
// every line is what the command printed) in terminal/term.html.
async function terminal(R, name, opts = {}) {
  const data = JSON.parse(fs.readFileSync(path.join(__dirname, 'terminal', `${name}.json`), 'utf8'));
  await R.page.goto('file://' + path.join(__dirname, 'terminal', 'term.html'));
  await R.start();
  await R.page.evaluate(([steps, o]) => window.play(steps, o), [data.steps, opts]);
}

const CLIPS = {
  // Cost (c3x plugin): a change priced from its OpenTofu plan, above the threshold of its
  // cost rule, so it needs a third approver; then the rules per workspace, changed
  // four-eyes. Needs a change priced above $500/mo (CHG-COST-A) and approved rules.
  async cost(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    const change = page.locator('.change-item:has-text("CHG-COST-A")').first();
    if (!(await change.isVisible())) await R.click('summary:has-text("demo/payments-infra")', { after: 700 });
    await R.click(change, { after: 1500 });
    await page.locator('#change-details .cost-section').evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'start' }));
    await R.wait(1200);
    await R.caption('c3x prices the OpenTofu plan: +$584 a month, now → after, resource by resource', 2600);
    await R.moveTo('#change-details .cost-section .security-advice');
    await R.caption('Above the $500 threshold: OPA asks for a third approver and adds risk', 2600);
    await R.click('#change-details .cost-section summary:has-text("resource")', { after: 2200 });
    await R.caption(null);
    await R.click('#nav-costrules', { after: 1800 });
    await R.caption('The threshold per OpenTofu workspace, changed at runtime: one admin proposes, another approves', 3200);
    await R.moveTo('#costrules-in-force tr:has-text("payments")'); await R.wait(1800);
    await R.scroll(600); await R.wait(2200);
    await R.caption(null);
  },

  // Drift (tfdriftcheck plugin): found by the hourly check, counted on the dashboard,
  // +25 risk on the workspace's changes, and the drift itself as a change to approve.
  // Needs a drifted workspace (DRIFT-1-1) of demo/payments-infra staging.
  async drift(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.moveTo('#stat-card-drift');
    await R.caption('Every hour each OpenTofu workspace is checked for drift; the dashboard counts it', 2400);
    await R.click('#stat-card-drift', { after: 1200 });
    const item = id => page.locator(`.change-item:has-text("${id}")`).first();
    if (!(await item('DRIFT-1-1').isVisible())) await R.click('summary:has-text("demo/payments-infra")', { after: 700 });
    await R.click(item('DRIFT-1-1'), { after: 1500 });
    await page.locator('#change-drift').evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'start' }));
    await R.wait(1000);
    await R.caption('A tag changed by hand, and an instance no state manages: the drift is a change to approve', 3400);
    await R.caption(null);
    await R.click(item('CHG-COST-B'), { after: 1500 });
    await page.locator('#change-drift').evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'center' }));
    await R.wait(900);
    await R.caption('Until it is resolved or accepted, every change of that workspace gets +25 risk', 2800);
    await R.caption(null);
    await R.click('#nav-drift', { after: 1800 });
    await R.caption('tofu plan -refresh-only -detailed-exitcode, and an inventory of what no state manages', 2600);
    await R.click('#drift-targets button:has-text("Details")', { after: 1600 });
    await page.locator('#drift-detail-card').evaluate(el => el.scrollIntoView({ behavior: 'smooth', block: 'start' }));
    await R.wait(2600);
    await R.caption(null);
  },

  // Four eyes: open a production change at 1 of 2, see why it scored, approve it, and
  // find the approval -- and the author's refused attempt -- in the audit log.
  async approval(R) {
    const { page } = R;
    await login(R);
    await R.click('text=acme/platform/payments-infra', { after: 600 });
    await R.click(':text("CHG-1042")', { after: 1300 });
    await R.moveTo('#change-details .approval-count'); await R.wait(1300);
    await R.click('#change-details .change-risk', { after: 1800 });
    await R.moveTo('#risk-modal, .modal:visible >> nth=0', { dy: 40 }).catch(() => {});
    await R.wait(1500);
    await page.keyboard.press('Escape'); await R.wait(200);
    if (await page.locator('.modal:visible .modal-close').count()) await R.click('.modal:visible .modal-close', { after: 500 });
    await R.click('#change-details button:has-text("Approve")', { after: 1600 });
    await R.moveTo('#change-details .approval-count'); await R.wait(1800);
    await R.click('#nav-audit-log', { after: 1200 });
    await R.type('#audit-filter-action', 'change.approve', 60);
    await R.click('#audit-log-section button:has-text("Refresh")', { after: 1300 });
    const denied = page.locator('#audit-log-list .audit-row:has-text("CHG-1042"):has-text("denied")').first();
    if (await denied.count()) { await R.click(denied, { after: 900 }); await R.scroll(320); await R.wait(2600); }
    else await R.wait(2200);
  },

  // Approvals are of a commit: a new commit starts the count again. An unscanned
  // production change needs a third approver.
  async approvals(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('text=acme/platform/network', { after: 600 });
    await R.click(':text("CHG-1044")', { after: 1400 });
    await R.moveTo('#change-details .approval-count');
    await R.caption('Production, and no security scan yet: three approvers are needed', 2600);
    await R.click('#change-details button:has-text("Approve")', { after: 1500 });
    await R.moveTo('#change-details .approval-count');
    await R.caption('1 of 3, for the commit that was reviewed', 2200);
    // What the GitLab release sync does when the merge request gets a new commit.
    await R.caption('A new commit is pushed to the merge request', 1600);
    R.sql(`UPDATE changes SET payload = jsonb_set(payload::jsonb, '{head_sha}', '"7c41d09e5a2f8b3c6d1e0f9a8b7c6d5e4f3a2b1c"')::text WHERE id = 'CHG-1044'`);
    await R.click(':text("CHG-1044")', { after: 1500 });
    await R.moveTo('#change-details .approval-count');
    await R.caption('Back to 0 of 3: the earlier approval was of another commit, and is listed but not counted', 3200);
    await R.moveTo('#change-details .approval-detail:has-text("earlier commits")').catch(() => {});
    await R.wait(1800);
    await R.caption(null);
  },

  // A scan finds a CVE exploited in the wild: risk goes up and a third approver is needed.
  async security(R) {
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('text=acme/platform/kubernetes', { after: 600 });
    await R.click(':text("CHG-1043")', { after: 1500 });
    await R.moveTo('#change-details .security-section'); await R.wait(1500);
    await R.moveTo('#change-details .approval-count'); await R.wait(1300);
    await R.click('#nav-security', { after: 1600 });
    await R.moveTo('#security-section tr:has-text("CHG-1043") >> nth=0', { dx: 900 }).catch(() => {});
    await R.wait(1800);
    await R.scroll(700); await R.wait(1600);
  },

  // Tofu Plan Ingest: attach an OpenTofu plan to a change; Diffplane scores it.
  async plan(R) {
    const { page } = R;
    await quietLogin(R, 'editor', 'editorpass');
    await R.click('#nav-ingest', { after: 900 });
    await R.type('#ingest-change-id', 'CHG-1045', 70);
    await page.keyboard.press('Escape');
    await R.click('#ingest-plan-output', { after: 200 });
    await page.locator('#ingest-plan-output').fill(PLAN_CDN);
    await R.wait(900);
    await R.scroll(300);
    for (const [id, v] of [['added', '1'], ['changed', '2'], ['destroyed', '0']]) {
      await R.click(`#ingest-resources-${id}`, { after: 80 });
      await page.keyboard.press('Control+A'); await page.keyboard.type(v, { delay: 60 });
    }
    await R.click('button:has-text("Submit Plan")', { after: 1600 });
    await R.moveTo('#ingest-result'); await R.wait(1200);
    await R.click('#nav-dashboard', { after: 900 });
    await R.click('text=acme/platform/edge-cdn', { after: 600 });
    await R.click(':text("CHG-1045")', { after: 1500 });
    await R.click('#change-details .change-risk', { after: 2600 });
  },

  // Tofu State Viz: staging and production side by side.
  async tfstate(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('#nav-tfstate', { after: 1400 });
    await R.click('#tfstate-tab-compare', { after: 900 });
    await R.click('#tfstate-compare-workspace-a', { after: 200 });
    await page.selectOption('#tfstate-compare-workspace-a', 'production'); await R.wait(400);
    await R.click('#tfstate-compare-workspace-b', { after: 200 });
    await page.selectOption('#tfstate-compare-workspace-b', 'staging'); await R.wait(400);
    await R.click('button:has-text("Compare States")', { after: 1500 });
    await R.scroll(450); await R.wait(2500);
  },

  // Policy as code: the deployment windows per datacenter and tool, and the dark theme.
  async policy(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('#nav-settings', { after: 1200 });
    await R.click('xpath=//span[text()="deployment_window.rego"]/ancestor::div[2]//button[text()="View"]', { after: 1500 });
    await R.click('summary:has-text("Show source")', { after: 600 });
    await page.evaluate(() => {
      const pre = [...document.querySelectorAll('details[open] pre, details[open] code')].find(x => x.textContent.includes('default_windows'));
      if (!pre) return;
      const box = pre.closest('pre') || pre;
      const at = box.textContent.indexOf('default_windows :=');
      const lines = box.textContent.slice(0, at).split('\n').length;
      box.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setTimeout(() => { box.scrollTop = Math.max(0, (lines - 3) * 18); }, 600);
    });
    await R.caption('Deployment windows per datacenter and per tool, in Rego: OPA decides, and refuses when unreachable', 3200);
    await R.scroll(400); await R.wait(1800);
    await R.caption(null);
    await page.keyboard.press('Escape');
    if (await page.locator('.modal:visible .modal-close').count()) await R.click('.modal:visible .modal-close', { after: 500 });
    await R.click('#nav-dashboard', { after: 900 });
    await R.click('text=acme/platform/payments-infra', { after: 500 });
    await R.click(':text("CHG-1041")', { after: 1000 });
    await R.click('#theme-toggle', { after: 2200 });
  },

  // Ansible Facts Viz: every host's facts before and after each deployment.
  async facts(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('#nav-facts', { after: 1500 });
    const option = await page.$eval('#facts-change', sel => [...sel.options].find(o => o.textContent.includes('CHG-2001'))?.value);
    if (option) { await R.click('#facts-change', { after: 200 }); await page.selectOption('#facts-change', option); await R.wait(1500); }
    const dep = await page.$eval('#facts-deployment', sel => {
      const o = [...sel.options]; return (o.find(x => /dc1/.test(x.textContent)) || o[o.length - 1])?.value; }).catch(() => null);
    if (dep) { await R.click('#facts-deployment', { after: 200 }); await page.selectOption('#facts-deployment', dep); await R.wait(1600); }
    await R.caption('Facts of host-dc1, captured before and after the deployment that GitLab CI requested', 2600);
    await R.click('summary:has-text("What was captured")', { after: 1400 });
    await R.click('summary:has-text("Raw facts")', { after: 900 });
    await R.scroll(500); await R.wait(1500);
    await R.caption(null);
    await R.scroll(-900);
    await R.click('.facts-tab[data-view="revert"]', { after: 1800 });
    await R.click('.facts-tab[data-view="plan"]', { after: 1800 });
  },

  // A development installation says so on every page.
  async 'dev-mode'(R) {
    const { page } = R;
    await quietLogin(R, 'viewer', 'viewpass');
    await R.moveTo('.environment-banner a');
    await R.caption('DIFFPLANE_ENV is not PROD: published development secrets are accepted, and the UI says so', 2800);
    await R.caption(null);
    await R.click('.environment-banner a', { after: 3000 });
    await R.scroll(450); await R.wait(3200);
    await R.scroll(500); await R.wait(3200);
    await R.scroll(600); await R.wait(2600);
  },

  // Deploy from the UI: the plan shows what runs where; a closed window is refused in
  // the dialog; the other datacenter deploys and its log streams in.
  async deploy(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('text=fake-gitlab:8080/acme/dns-infra', { after: 600 });
    await R.click(':text("CHG-2003")', { after: 1400 });
    await R.click('#change-details button:has-text("Deploy Change")', { after: 1500 });
    await R.caption('The deploy plan: OpenTofu, the approved commit, and what each datacenter runs', 2400);
    await R.click('#deployment-plan-datacenter', { after: 200 });
    await page.selectOption('#deployment-plan-datacenter', 'dc2'); await R.wait(1200);
    await R.caption(null);
    await R.click('#deployment-modal .modal-footer button:has-text("Deploy")', { after: 1600 });
    await R.moveTo('#deployment-error');
    await R.caption('dc2 has no OpenTofu window: refused by policy, nothing ran', 2600);
    await R.click('#deployment-plan-datacenter', { after: 200 });
    await page.selectOption('#deployment-plan-datacenter', 'dc1'); await R.wait(900);
    await R.caption(null);
    await R.click('#deployment-modal .modal-footer button:has-text("Deploy")', { after: 800 });
    await page.waitForFunction(() => /succeeded|failed/.test(document.getElementById('deployment-log-status')?.textContent || ''),
                               null, { timeout: 120000 });
    await R.wait(800);
    await R.moveTo('#deployment-logs-modal .modal-header', { dy: 300 });
    await R.caption('tofu init and apply on tf-dc1, the only executor holding dc1’s credential', 2000);
    await R.scroll(900, 40); await R.wait(1800);
    await R.caption(null);
    await R.click('#deployment-logs-modal .modal-footer button:has-text("Close")', { after: 1200 });
    await R.scroll(700); await R.wait(2000);
  },

  // What GitLab CI did, reviewed in Diffplane: who asked (pipeline, job, user), where it
  // ran, the logs, and the refusals in the audit log.
  async 'gitlab-ci-deploy'(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('text=fake-gitlab:8080/acme/payments-infra', { after: 600 });
    await R.click(':text("CHG-2001")', { after: 1500 });
    await R.scroll(650); await R.wait(600);
    await R.moveTo('#change-details .deployment-item >> nth=0', { dy: 70 });
    await R.caption('Deployed by GitLab CI to dc1 and dc2: the pipeline, job and GitLab user, the node and the commit', 3000);
    await R.caption(null);
    await R.click('#change-details .deployment-item >> nth=0 >> button:has-text("View Logs")', { after: 1800 });
    await R.moveTo('#deployment-logs-modal .modal-header', { dy: 300 });
    await R.caption('The Ansible run on receptor-dc2, as the GitLab job printed it', 1600);
    await R.scroll(1000, 40); await R.wait(1500);
    await R.caption(null);
    await R.click('#deployment-logs-modal .modal-footer button:has-text("Close")', { after: 800 });
    await R.scroll(-1200);
    await R.click('text=fake-gitlab:8080/acme/network-infra', { after: 600 });
    await R.click(':text("CHG-2002")', { after: 1400 });
    await R.scroll(650); await R.wait(500);
    await R.click('#change-details .deployment-item >> nth=0 >> button:has-text("View Logs")', { after: 1600 });
    await R.moveTo('#deployment-logs-modal .modal-header', { dy: 300 });
    await R.caption('OpenTofu on tf-dc1', 1200);
    await R.scroll(900, 40); await R.wait(1300);
    await R.caption(null);
    await R.click('#deployment-logs-modal .modal-footer button:has-text("Close")', { after: 800 });
    await R.click('#nav-audit-log', { after: 1200 });
    await R.type('#audit-filter-actor', 'gitlab-ci', 70);
    await R.click('#audit-log-section button:has-text("Refresh")', { after: 1300 });
    await R.caption('Every request from GitLab, allowed or refused, in the audit log', 1800);
    for (const status of ['denied', 'failed']) {
      const row = page.locator(`#audit-log-list .audit-row:has-text("${status}")`).first();
      if (await row.count()) { await R.click(row, { after: 1900 }); }
    }
    await R.caption(null);
    await R.wait(1200);
  },

  // The ledger: chain and signed checkpoints verified; a database edit is caught.
  async ledger(R) {
    const { page } = R;
    await quietLogin(R, 'admin', 'adminpass');
    await R.click('#nav-audit-log', { after: 1300 });
    await R.click('#audit-log-list .audit-row >> nth=0', { after: 1400 });
    await R.caption('Each record carries the hash of the one before it', 2000);
    await R.click('#audit-checkpoint-button', { after: 1800 });
    await R.moveTo('#audit-verify-result');
    await R.caption('A signed checkpoint, written to the database and outside it; the whole chain verifies', 2800);
    // The forgery from the audit-verify terminal clip: a superuser switches the
    // append-only trigger off and rewrites who approved CHG-1042.
    const id = R.sql("SELECT id FROM audit_log WHERE action='change.approve' AND resource_id='CHG-1042' AND actor='reviewer' AND status='success' ORDER BY id LIMIT 1");
    await R.caption(`Meanwhile a database superuser rewrites record #${id}: who approved CHG-1042`, 2400);
    R.sql(`ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only; UPDATE audit_log SET actor='editor' WHERE id=${id}`);
    await R.click('#audit-verify-button', { after: 1800 });
    await R.moveTo('#audit-verify-result');
    await R.caption(`Caught: record #${id} no longer matches its hash`, 3000);
    await R.caption(null);
    R.sql(`UPDATE audit_log SET actor='reviewer' WHERE id=${id}; ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only`);
  },

  // Terminal clips (terminal/<name>.json, from terminal/capture.py).
  async 'gitlab-ci-job'(R) { await terminal(R, 'gitlab-ci-job', { footer: 'gitlab', brand: 'GitLab CI job log', prompt: '$' }); },
  async 'audit-verify'(R) { await terminal(R, 'audit-verify', { brand: 'diffplane · audit ledger', holdMs: 2400 }); },
  async 'secret-rotation'(R) { await terminal(R, 'secret-rotation', { brand: 'diffplane · secrets', holdMs: 2600 }); },
  async 'receptor-node'(R) { await terminal(R, 'receptor-node', { brand: 'diffplane · receptor mesh', holdMs: 2600 }); },
  // Merged to main is not deployed: the main pipeline's deploy job during a code freeze,
  // then the same job after it (capture merge-freeze first; merge-deploy waits for its end).
  async 'merge-freeze'(R) { await terminal(R, 'merge-freeze', { footer: 'gitlab', brand: 'merge to main · GitLab CI → Diffplane', prompt: '$', holdMs: 3000 }); },
  async 'merge-deploy'(R) { await terminal(R, 'merge-deploy', { footer: 'gitlab', brand: 'merge to main · GitLab CI → Diffplane', prompt: '$', holdMs: 3000 }); },
};

const PLAN_CDN = `OpenTofu will perform the following actions:

  # aws_cloudfront_cache_policy.static_assets will be created
  + resource "aws_cloudfront_cache_policy" "static_assets" {
      + default_ttl = 604800
      + max_ttl     = 2592000
      + name        = "static-assets-7d"
    }

  # aws_cloudfront_distribution.web will be updated in-place
  ~ resource "aws_cloudfront_distribution" "web" {
        id = "E2QWRUHAPOMQZL"
      ~ ordered_cache_behavior {
          ~ cache_policy_id = "658327ea-f89d-4fab-a63d-7e88639e58f6" -> (known after apply)
            path_pattern    = "/assets/*"
        }
    }

  # aws_wafv2_web_acl.edge will be updated in-place
  ~ resource "aws_wafv2_web_acl" "edge" {
      ~ rule { name = "rate-limit" ~ limit = 2000 -> 1000 }
    }

Plan: 1 to add, 2 to change, 0 to destroy.
`;

function encode(frames, outdir, clip) {
  if (frames.length < 2) throw new Error('no frames captured');
  const list = path.join(outdir, `.frames-${clip}`, 'list.txt');
  let s = '';
  for (let i = 0; i < frames.length; i++) {
    const d = i + 1 < frames.length ? Math.max(0.001, frames[i + 1].t - frames[i].t) : 0.8;
    s += `file '${frames[i].file}'\nduration ${d.toFixed(4)}\n`;
  }
  s += `file '${frames[frames.length - 1].file}'\n`;
  fs.writeFileSync(list, s);
  const base = path.join(outdir, clip);
  const tmp = path.join(outdir, `.frames-${clip}`, 'clip.mp4');
  const run = args => execFileSync('ffmpeg', ['-v', 'error', '-y', ...args], { stdio: 'inherit' });
  const vf = 'fps=30,scale=1440:900:flags=lanczos,format=yuv420p';
  run(['-f', 'concat', '-safe', '0', '-i', list, '-vf', vf, '-c:v', 'libx264', '-preset', 'slow', '-crf', '20',
       '-movflags', '+faststart', '-an', tmp]);
  run(['-i', tmp, '-vf', 'fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle',
       `${base}.gif`]);
  fs.rmSync(path.join(outdir, `.frames-${clip}`), { recursive: true, force: true });
}

(async () => {
  const [clip, outdir] = process.argv.slice(2);
  fs.mkdirSync(outdir, { recursive: true });
  const R = await setup(outdir, clip);
  try { await CLIPS[clip](R); }
  catch (e) { await R.page.screenshot({ path: path.join(outdir, `${clip}-error.png`) }); throw e; }
  const { frames } = await R.stop();
  encode(frames, outdir, clip);
  console.log(clip, 'frames', frames.length, 'seconds', (frames.at(-1).t - frames[0].t).toFixed(1));
})().catch(e => { console.error(e); process.exit(1); });

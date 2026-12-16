# Videos for the Help guides

Each Help guide in the Diffplane repository (`docs/HELP_*.md`, published under
**Help** on diffplane.dev/docs) gets one short clip of the feature in action. This is
the list of clips to record, and how to publish them.

## Publishing a clip

1. Record it into `assets/media/` as `<clip>.webm`, `<clip>.mp4` and a poster
   `<clip>.jpg` (the same set `record.js` produces).
2. In the guide, replace the placeholder comment at the top
   (`<!-- VIDEO <clip>: ... -->`) with:

   ```html
   <video controls muted playsinline preload="none" poster="https://diffplane.dev/assets/media/<clip>.jpg"
          aria-label="<caption from the table below>">
     <source src="https://diffplane.dev/assets/media/<clip>.webm" type="video/webm">
     <source src="https://diffplane.dev/assets/media/<clip>.mp4" type="video/mp4">
   </video>
   ```

   Use absolute URLs: `build.py` leaves them alone, and the video files stay out of the
   Diffplane repository.
3. Commit the media here first, then the guide in diffplane/diffplane, so the page
   never links a clip that is not deployed yet.

Keep clips short: **20 to 45 seconds**, no sound, readable at 1280x720.

## Two kinds of clip

* **UI clips** are added to `CLIPS` in `record.js` and recorded from the seeded demo
  stack (see README.md), so they can be re-recorded after any UI change.
* **Terminal clips** (API, CLI and Kubernetes features) should also be reproducible:
  keep a script per clip next to `record.js` (for example a VHS tape,
  `<clip>.tape`) and render it to the same three files. Use a 100x28 terminal, a
  large font, and `diffplane.example.com` hosts, never real ones.

## Clips

All of them except `helm-install` are recorded (`record.js` `CLIPS`, and
`terminal/capture.py` for the terminal ones); the shot lists below were the starting
point, the scripts are what is current.

| Clip | Guide | Kind | Caption (`aria-label`) |
|---|---|---|---|
| `approvals` | HELP_APPROVALS.md | UI | A production change with no security scan needs three approvers; after a new commit the earlier approval is listed but no longer counted |
| `deploy` | HELP_DEPLOYING.md | UI | Deploying an approved OpenTofu change: the plan, a datacenter whose window is closed refused in the dialog, then the other datacenter deployed with its log |
| `gitlab-ci-deploy` | HELP_GITLAB_CI_DEPLOY.md, website | UI | Reviewing GitLab CI deployments in Diffplane: the deployments per datacenter, their logs, and the refused requests in the audit log |
| `gitlab-ci-job` | HELP_GITLAB_CI_DEPLOY.md | terminal | Five GitLab deploy jobs: Ansible in dc2, OpenTofu in dc1, a closed window in dc2, a retried job refused as already deployed, and an unprotected branch refused |
| `ledger` | HELP_AUDIT_INTEGRITY.md, website | UI | The Audit Log page: a record with its hashes, a checkpoint written, the chain verified, then a record edited in the database and the verification catching it |
| `audit-verify` | HELP_AUDIT_INTEGRITY.md | terminal | In a terminal: the chain verifies; the application login and the schema owner cannot edit a record; a superuser disables the trigger and edits one; verification names the record |
| `secret-rotation` | HELP_SECRET_ROTATION.md | terminal | Rotating a secret in AWS Secrets Manager: the value is generated and never shown, a chosen value is refused, a missing secret is not created, all of it audited |
| `receptor-node` | HELP_RECEPTOR_NODES.md | terminal | Registering a Receptor node and issuing its install bundle: only the certificate serial and fingerprint are kept, and the issue is audited |
| `dev-mode` | HELP_DEVELOPMENT_MODE.md | UI | The development banner on every page, and the page explaining what development mode allows |
| `facts` | (Ansible Facts Viz) | UI | Host facts before and after a GitLab CI deployment |
| `cost` | HELP_COST.md, website | UI | A change priced at 584 dollars a month more needs a third approver; the cost rules per workspace |
| `drift` | HELP_DRIFT.md, website | UI | The hourly drift check finds a tag changed by hand and an unmanaged instance; the drift change and the +25 risk on the workspace's changes |
| `helm-install` | HELP_INSTALL_HELM.md | terminal | **Not recorded**: needs a Kubernetes cluster and a published, signed chart |

The home page clips (`approval`, `hero`, `security`, `plan`, `tfstate`, `policy`) are
re-recorded with the rest (`cost` and `drift` too: they need the data noted above their clips in `record.js`, a priced change and a drifted workspace); `approval` now shows "1 of 2" because `seed.py` attaches a
clean scan to `CHG-1042`.

### dev-mode

`record.js` hides `.environment-banner` on every clip; this one must **not** (skip the
`addStyleTag` rule for it).

1. The login page with the orange **DEVELOPMENT MODE!** bar. Sign in.
2. Hover the bar, click it: the "Development mode" page. Scroll slowly through
   "Not active in development mode".
3. Terminal: `curl -s localhost:8090/api/health` shows `"environment": "dev"`.
4. Terminal, on a throwaway stack: start once with `DIFFPLANE_ENV=PROD` (it refuses
   the published secrets, which is fine: what matters is the recorded start), then with
   `DEV`, and show the refusal: `This database has run in production; it cannot be
   started with DIFFPLANE_ENV=dev.`

### approvals

Needs a seed with a production change that has **no** security result, and the
`approver` demo user (`approver` / `approverpass`, in the compose files).

1. Open the change: **0 of 3 approvals for commit `aaaaaaaa`**. Hover the count.
2. As `editor` (the author), Approve: refused, four-eyes.
3. As `admin` and `reviewer`, Approve: **2 of 3**, still pending.
4. Push a new commit (re-run the release sync with a new SHA): the count drops to 0,
   and "earlier commits (not counted)" lists the two approvals.
5. Three approvals of the new commit: **approved**.

### deploy

1. An approved change with deploy settings: click **Deploy**, pause on the deploy plan
   (executor, settings, commit), confirm, and watch the status reach `succeeded`.
2. Terminal: queue a deployment row by hand with `psql` as the application login
   (on a stack running with `DIFFPLANE_ENV=PROD`) and show it failing with `its
   deployment order is unsigned or the signature does not match`.

### gitlab-ci-deploy

Per the guide: the pipeline in GitLab with jobs for dc1 and dc2, a job log showing
Diffplane's decision and the run, and one refused job (for example outside the
deployment window) with its reason.

### audit-verify

1. `curl -s -b cookies.txt .../api/audit-log/verify | python3 -m json.tool`:
   `"valid": true`.
2. `scripts/audit_integrity.py verify --anchors audit-anchors.jsonl`, exit status 0.
3. As the database owner, edit one audit record (on a throwaway stack), verify again:
   `"valid": false`, `broken_at`, `record contents do not match its stored hash`.

### secret-rotation

1. Rotate `myapp/db-password` on the MiniStack AWS backend: the response has no value.
2. Supply `new_value`: refused.
3. Rotate a path that does not exist: `404`.
4. The audit log entries for all three.

### receptor-node

1. Register `exec-01.dc1.example.com`, then `POST .../nodes/exec-01.dc1.example.com/bundle`
   (pipe through `jq 'del(.node_key)'` so the key never appears on screen).
2. The certificate's serial and fingerprint recorded on the node
   (`GET .../ansible_receptor/nodes/exec-01.dc1.example.com`, its metadata; the UI
   does not show them yet) and the `node.certificate.issue` record in the Audit Log
   page.
3. The node's log refusing unsigned work: `could not verify signature: signature is
   empty`.

### helm-install

1. `cosign verify` of the chart: the certificate from `release.yml`.
2. `helm install ... --version <version>` with the two secrets.
3. `kubectl logs` of a pod started with a published development secret: the refusal
   listing it. Fix the secret; the pod becomes ready.

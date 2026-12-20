# Recording the clips

`assets/media/*.gif` are recorded from a real Diffplane stack with
seeded demo data: UI clips in a headless browser, terminal clips from commands run
against the same stack. To re-record after a change:

```sh
# 1. The stack (diffplane-rec, on 127.0.0.1:8090 only): the full docker-compose.yml of
#    the diffplane repo (DIFFPLANE_REPO, default ../../../diffplane_security) plus
#    stack.yml: a fake GitLab, a Receptor node, an SSH host and an OpenTofu executor per
#    datacenter (dc1, dc2), and a throwaway Receptor CA in .pki/ (gitignored).
./stack.sh up            # run it again if Keycloak was too slow the first time
until curl -sf localhost:8090/api/health/ready >/dev/null; do sleep 3; done

# 2. Demo data: changes, plans, scans, approvals and OpenTofu state ...
python3 seed.py http://localhost:8090
#    ... and the GitLab CI demo: three repositories, CHG-2001..2003 approved
sha() { ./stack.sh exec -T fake-gitlab python /demo/fake_gitlab.py sha "$1"; }
DIFFPLANE_URL=http://localhost:8090 python3 "$DIFFPLANE_REPO/examples/gitlab-ci-datacenters/demo/setup_demo.py" \
    $(sha acme/payments-infra) $(sha acme/network-infra) $(sha acme/dns-infra)

# 3. Terminal clips: runs the GitLab CI jobs (which the UI clips then show) and the API
#    calls, and keeps their real output in terminal/<clip>.json. gitlab-ci-job first.
python3 terminal/capture.py gitlab-ci-job      # also secret-rotation receptor-node audit-verify
#    The merge clips: a code freeze (OPA data in .opa-data, ending FREEZE_MINUTES later,
#    default 6) refuses the main pipeline's deploy job; merge-deploy waits for the end
#    of the freeze and runs the same job again. Before gitlab-ci-job, which deploys the
#    same commit.
python3 terminal/capture.py merge-freeze && python3 terminal/capture.py merge-deploy

# 4. Save that state: clips that change data (approval, approvals, plan, deploy, ledger)
#    start from it again with ./snapshot.sh restore.
./snapshot.sh save

# 5. Record (npm i @playwright/test; needs ffmpeg)
for c in approval approvals security plan tfstate policy facts dev-mode deploy \
         gitlab-ci-deploy ledger gitlab-ci-job merge-freeze merge-deploy audit-verify secret-rotation receptor-node; do
    node record.js $c ../../assets/media
done
./stack.sh down          # removes the stack and its volumes
```

`record.js` draws a cursor (headless Chrome has none), hides the DEVELOPMENT banner
(except in `dev-mode`), can caption a step (`R.caption`) and run SQL in the stack's
database (`R.sql`, for the ledger clip's forgery, which it undoes afterwards). It
captures frames through the Chrome screencast and encodes an animated GIF (960 px, 12 fps). The pages show the GIFs; there are no videos.
`hero.jpg` is the social preview image (`og:image`), a frame of the hero clip.
Terminal clips replay `terminal/<clip>.json` in `terminal/term.html`; the commands are
shown with `https://diffplane.example.com` as the host. A long clip takes several
minutes to encode (VP9).

The hero clip is `approval` without its first 4.2 s (the login).

#!/usr/bin/env python3
"""Run a terminal clip's steps for real and save what they printed.

    python3 capture.py <clip>          writes terminal/<clip>.json

Each step is a command shown on screen (`show`) and the command that actually runs
(`run`, default: the same); usually they differ only in that `run` reaches the
recording stack through ../stack.sh. record.js `term:<clip>` then replays the JSON in a
terminal, so the clip shows exactly what ran. GitLab's collapsible-section markers are
rendered as the section header GitLab shows.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STACK = os.path.join(HERE, "..", "stack.sh")
REPO = os.path.abspath(os.environ.get("DIFFPLANE_REPO", os.path.join(HERE, "..", "..", "..", "..", "diffplane_security")))


def ci_job(project, datacenter, job, pipeline=4311, user="maria", extra=""):
    """A GitLab CI job of the dc1/dc2 example: GitLab's predefined variables and the
    job's ID token (minted by the stack's fake GitLab), running ci/diffplane_deploy.py."""
    return (f'out=$(mktemp); dc() {{ "{STACK}" "$@"; }}; '
            f'sha=$(dc exec -T fake-gitlab python /demo/fake_gitlab.py sha {project}); '
            f'token=$(dc exec -T fake-gitlab python /demo/fake_gitlab.py token {project} "$sha" '
            f'--job {job} --pipeline {pipeline} --user {user} {extra}); '
            f'dc run --rm --no-deps -T -e CI_PROJECT_URL=http://fake-gitlab:8080/{project} '
            f'-e CI_COMMIT_SHA="$sha" -e CI_COMMIT_SHORT_SHA="$(echo $sha | cut -c1-8)" '
            f'-e DIFFPLANE_ID_TOKEN="$token" -e DEPLOY_DATACENTER={datacenter} ci-job > "$out" 2>&1; rc=$?; '
            f'grep -v " Container " "$out"; rm -f "$out"; exit $rc')


CLIPS = {
    # The GitLab side of a CI deployment: what each job prints.
    "gitlab-ci-job": [
        # Off screen: the first pipeline's deploy:dc1, which the retry below runs into.
        {"hidden": True, "run": ci_job("acme/payments-infra", "dc1", 18764, pipeline=4310)},
        {"title": "GitLab job deploy:dc2 · acme/payments-infra · Ansible on receptor-dc2",
         "show": "python3 ci/diffplane_deploy.py", "run": ci_job("acme/payments-infra", "dc2", 18771)},
        {"title": "GitLab job deploy:dc1 · acme/network-infra · OpenTofu on tf-dc1",
         "show": "python3 ci/diffplane_deploy.py", "run": ci_job("acme/network-infra", "dc1", 18772)},
        {"title": "GitLab job deploy:dc2 · acme/network-infra · no OpenTofu window in dc2",
         "show": "python3 ci/diffplane_deploy.py", "run": ci_job("acme/network-infra", "dc2", 18773)},
        {"title": "deploy:dc1 retried · acme/payments-infra · same commit, already deployed",
         "show": "python3 ci/diffplane_deploy.py", "run": ci_job("acme/payments-infra", "dc1", 18774)},
        {"title": "A pipeline on an unprotected branch",
         "show": "python3 ci/diffplane_deploy.py",
         "run": ci_job("acme/payments-infra", "dc1", 18775, extra="--ref feature/x --unprotected")},
    ],
}

# Commands against the stack's database, as they would be typed in a psql session.
def psql(user, sql):
    return f'"{STACK}" exec -T db psql -U {user} -d diffplane -v ON_ERROR_STOP=1 -c "{sql}"'


API = "localhost:8090"
LOGIN = f'curl -s -o /dev/null -c "$CJ" -d username=admin -d password=adminpass {API}/login'


def tamper_target():
    """The reviewer's approval of CHG-1042: rewriting who approved is the forgery
    the chain must catch."""
    out = subprocess.run(["sh", "-c", psql("diffplane", "SELECT id FROM audit_log WHERE action='change.approve' "
                                           "AND resource_id='CHG-1042' AND actor='reviewer' AND status='success' "
                                           "ORDER BY id LIMIT 1") + " -tA"], capture_output=True, text=True, cwd=REPO)
    return out.stdout.strip()


def audit_verify_steps():
    rid = tamper_target()
    edit = f"UPDATE audit_log SET actor='editor' WHERE id={rid}"
    verify = f"curl -s -b cookies.txt {API}/api/audit-log/verify | jq '{{valid, checked, broken_at, reason}}'"
    return [
        {"hidden": True, "run": LOGIN},
        {"title": "The audit log, verified: every record's hash recomputed", "show": verify.replace("checked, broken_at, reason", "records_chained, head_id, checkpoints_checked"),
         "run": verify.replace("checked, broken_at, reason", "records_chained, head_id, checkpoints_checked").replace("cookies.txt", '"$CJ"')},
        {"title": f"Rewrite who approved CHG-1042 (record {rid}): as the application's own login",
         "show": f'psql -U diffplane_app -c "{edit}"', "run": psql("diffplane_app", edit)},
        {"title": "As the schema owner: the append-only trigger refuses it",
         "show": f'psql -U diffplane -c "{edit}"', "run": psql("diffplane", edit)},
        {"title": "A superuser switches the trigger off first",
         "show": f'psql -U diffplane -c "ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only; {edit}"',
         "run": psql("diffplane", f"ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only; {edit}")},
        {"title": "Verify again: the edited record no longer matches its hash",
         "show": verify, "run": verify.replace("cookies.txt", '"$CJ"')},
        # Put the record back as it was (the chain verifies again) and the trigger on.
        {"hidden": True, "run": psql("diffplane", f"UPDATE audit_log SET actor='reviewer' WHERE id={rid}; "
                                                  "ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only")},
        {"hidden": True, "run": verify.replace("cookies.txt", '"$CJ"') + " | grep -q '\"valid\": true'"},
    ]


SECRETS = f"{API}/api/plugins/secrets_manager"


def secret_rotation_steps():
    rotate = lambda body: (f"curl -s -b cookies.txt -X POST {SECRETS}/rotate -H 'Content-Type: application/json' "
                           f"-d '{body}' | jq")
    return [
        {"hidden": True, "run": LOGIN},
        # An AWS Secrets Manager backend (the MiniStack emulator) holding myapp/db-password.
        {"hidden": True, "run": f'"{STACK}" exec -T ministack sh -c "awslocal secretsmanager create-secret '
                                f'--name myapp/db-password --secret-string initial-value >/dev/null 2>&1 || true" ; '
                                f'curl -s -b "$CJ" {SECRETS}/backends | grep -q aws-ministack || '
                                f'curl -s -b "$CJ" -X POST {SECRETS}/backends -H "Content-Type: application/json" '
                                f'-d \'{{"backend_name": "aws-ministack", "backend_type": "aws", '
                                f'"config": {{"region": "us-east-1"}}}}\''},
        {"title": "Rotate myapp/db-password: the value is generated by Diffplane, and never shown",
         "show": rotate('{"backend_id": 1, "secret_path": "myapp/db-password"}'),
         "run": rotate('{"backend_id": 1, "secret_path": "myapp/db-password"}').replace("cookies.txt", '"$CJ"')},
        {"title": "Choosing the new value yourself is refused (and audited)",
         "show": rotate('{"backend_id": 1, "secret_path": "myapp/db-password", "new_value": "hunter2"}'),
         "run": rotate('{"backend_id": 1, "secret_path": "myapp/db-password", "new_value": "hunter2"}').replace("cookies.txt", '"$CJ"')},
        {"title": "A secret that does not exist is not created",
         "show": rotate('{"backend_id": 1, "secret_path": "myapp/db-pasword"}'),
         "run": rotate('{"backend_id": 1, "secret_path": "myapp/db-pasword"}').replace("cookies.txt", '"$CJ"')},
        {"title": "All three, in the audit log",
         "show": f"curl -s -b cookies.txt '{API}/api/audit-log?resource_type=secret&limit=3' | "
                 "jq -c '.[] | {actor, action, resource_id, status, details}'",
         "run": f"curl -s -b \"$CJ\" '{API}/api/audit-log?resource_type=secret&limit=3' | "
                "jq -c '.[] | {actor, action, resource_id, status, details}'"},
    ]


NODES = f"{API}/api/plugins/ansible_receptor/nodes"
NODE = "exec-01.dc1.example.com"


def receptor_node_steps():
    register = (f"curl -s -b cookies.txt -X POST {NODES} -H 'Content-Type: application/json' -d "
                f"'{{\"node_id\": \"{NODE}\", \"node_name\": \"exec-01\", \"datacenter\": \"dc1\", "
                f"\"address\": \"{NODE}:27199\"}}' | jq '{{node_id, datacenter, address, status}}'")
    bundle = (f"curl -s -b cookies.txt -X POST {NODES}/{NODE}/bundle | "
              "jq 'del(.node_key) | {node_id, serial, fingerprint, not_after, "
              "node_crt: (.node_crt[0:64] + \"...\"), ca_crt: (.ca_crt[0:64] + \"...\")}'")
    node = f"curl -s -b cookies.txt {NODES}/{NODE} | jq '.node_metadata.certificate'"
    audit = (f"curl -s -b cookies.txt '{API}/api/audit-log?action=node.certificate.issue&limit=1' | "
             "jq '.[0] | {actor, action, resource_id, details}'")
    cj = lambda c: c.replace("cookies.txt", '"$CJ"')
    return [
        {"hidden": True, "run": LOGIN},
        {"title": "Register the node", "show": register, "run": cj(register)},
        {"title": "Issue its install bundle (the private key is left out on screen)", "show": bundle, "run": cj(bundle)},
        {"title": "Only the certificate's serial and fingerprint are kept", "show": node, "run": cj(node)},
        {"title": "...and the issue is audited", "show": audit, "run": cj(audit)},
    ]


SECTION = re.compile(r"(?:\x1b\[0K)?section_(start|end):\d+:[\w.-]+[\r\n]+(?:\x1b\[0K)?")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def clean(text):
    def section(m):
        return "\x00SECTION\x00" if m.group(1) == "start" else ""
    text = SECTION.sub(section, text)
    text = ANSI.sub("", text).replace("\r", "")
    # The start marker is followed by the header text on the same line.
    return text.replace("\x00SECTION\x00", "▾ ")


# --- Merged to main is not deployed: a code freeze, then the same job after it ------------
# The freeze is OPA data (policies/deployment_window.rego, data.diffplane_freezes), in a
# directory the recording stack's OPA watches (stack.yml: .opa-data -> /recdata). It ends
# FREEZE_MINUTES after `merge-freeze` is captured; `merge-deploy` waits for that, so both
# clips show what really happened on either side of it.
FREEZE_FILE = os.path.join(HERE, "..", ".opa-data", "diffplane_freezes", "data.json")
FREEZE_MINUTES = int(os.environ.get("FREEZE_MINUTES", "6"))
MERGE_TITLE = "Pipeline 4402 on main · acme/network-infra · MR !412 merged, CHG-2002 approved by two people"


def merge_freeze_steps():
    from datetime import datetime, timedelta, timezone
    until = (datetime.now(timezone.utc) + timedelta(minutes=FREEZE_MINUTES)).strftime("%Y-%m-%dT%H:%M:00Z")
    freeze = {"year-end-release": {"reason": "Year-end release freeze", "from": "2026-12-18T00:00:00Z",
                                   "until": until, "environments": ["production"]}}
    os.makedirs(os.path.dirname(FREEZE_FILE), exist_ok=True)
    with open(FREEZE_FILE, "w") as f:
        json.dump(freeze, f, indent=2)
        f.write("\n")
    audit = (f"curl -s -b cookies.txt '{API}/api/audit-log?action=deployment.start&log_status=failed&limit=1' | "
             "jq '.[0] | {actor, action, status, resource_id, reason: .details.error}'")
    return [
        {"hidden": True, "run": "sleep 5"},   # OPA's --watch picks the file up
        {"hidden": True, "run": LOGIN},
        {"title": "The release manager's code freeze: OPA data, reviewed and versioned like the policies",
         "show": "cat policy-data/diffplane_freezes/data.json", "run": f'cat "{FREEZE_FILE}"', "footer": "none"},
        {"title": f"{MERGE_TITLE} · job deploy:dc1", "show": "python3 ci/diffplane_deploy.py",
         "run": ci_job("acme/network-infra", "dc1", 18801, pipeline=4402)},
        {"title": "Nothing ran. The refusal is in Diffplane's audit log",
         "show": audit, "run": audit.replace("cookies.txt", '"$CJ"'), "footer": "none"},
    ]


def merge_deploy_steps():
    with open(FREEZE_FILE) as f:
        until = json.load(f)["year-end-release"]["until"]
    wait = (f'until [ "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \\> "{until}" ]; do sleep 5; done')
    return [
        {"hidden": True, "run": wait},
        {"title": f"The freeze ended at {until}", "show": "date -u +%Y-%m-%dT%H:%M:%SZ", "footer": "none"},
        {"title": "Pipeline 4402 on main · acme/network-infra · CHG-2002 approved · job deploy:dc1 retried after the freeze",
         "show": "python3 ci/diffplane_deploy.py", "run": ci_job("acme/network-infra", "dc1", 18802, pipeline=4402)},
        {"hidden": True, "run": f'rm -f "{FREEZE_FILE}"'},
    ]


BUILDERS = {"merge-freeze": merge_freeze_steps, "merge-deploy": merge_deploy_steps,
            "audit-verify": audit_verify_steps, "secret-rotation": secret_rotation_steps,
            "receptor-node": receptor_node_steps}


def main(clip):
    import tempfile
    steps = []
    work = tempfile.mkdtemp(prefix="capture-")
    env = {**os.environ, "CJ": os.path.join(work, "cookies.txt")}
    for step in (CLIPS[clip] if clip in CLIPS else BUILDERS[clip]()):
        r = subprocess.run(["sh", "-c", step.get("run", step.get("show"))], cwd=REPO, capture_output=True, text=True,
                           timeout=900, env=env)
        out = clean(r.stdout + r.stderr).rstrip("\n")
        if step.get("hidden"):
            if r.returncode:
                sys.exit(f"setup step failed ({r.returncode}): {step['run']}\n{out}")
            continue
        print(f"== {step['title']}", flush=True)
        print(out[-2000:], flush=True)
        steps.append({"title": step.get("title"), "cmd": step["show"].replace(API, "https://diffplane.example.com"), "output": out, "exit": r.returncode,
                      **({"footer": step["footer"]} if step.get("footer") else {})})
    path = os.path.join(HERE, f"{clip}.json")
    with open(path, "w") as f:
        json.dump({"clip": clip, "steps": steps}, f, indent=1, ensure_ascii=False)
    print("wrote", path)


if __name__ == "__main__":
    main(sys.argv[1])

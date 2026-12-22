# Operations

These commands are a manual reference; the repository-root ops session normally
runs them for you. Load `scripts/env.sh` first. The [operating guide](operating-guide.md)
covers research interaction, and [CLI and tools](cli-and-tools.md) lists commands.

## Services and activity

From the repository root, name the project to start its services and workers.

| Command | Purpose |
| --- | --- |
| `pharos verify up <project>` | Start the required proof-verification service |
| `pharos index up <project>` | Start shared search caches |
| `pharos monitor up <project>` | Start process and resource sampling |
| `pharos main start <project> --tag <tag>` | Start the main session in tmux `pharos-v3-<tag>` |
| `pharos start <project>` | Resume workers from their assignments and saved memory |
| `scripts/keep-projects.sh <project>...` | Keep the named projects running, in tmux `pharos-keep` |

Use `pharos list` for project names, models, and live worker counts. To check a service
from the repository root, choose one project or omit the name for all projects.

| Service | All projects | One project |
| --- | --- | --- |
| Verification | `pharos verify status` | `pharos verify status <project>` |
| Search index | `pharos index status` | `pharos index status <project>` |
| Monitor | `pharos monitor status` | `pharos monitor status <project>` |

Outside project folders, `up` and `down` always require a project name.
At a project root, `status`, `up`, and `down` default to that project alone.
Worker and helper directories reject these service commands.

From the repository root, use `pharos main status` for main sessions and
`pharos status <project>` for workers. The main agent writes assignments
before starting workers. Attach to its tmux session for instructions.
`pharos chat <project>` is for discussion; its messages do not automatically
become research instructions and decisions must be given to the main session.

Worker logs are in `<project>/workers/<name>/logs/`, verification logs in
`<project>/verifier/`, and monitoring records in `<project>/monitor.jsonl`.
Index logs are under `runtime/logs/index-<project>.log`.

## Stop and recover

For a complete stop, tell the root ops session which project to stop and keep
stopped. `pharos stop`, including `--force`, stops only workers; ops must also
end that project's main session, helpers, paper loops, identified model and
computation tasks, and project services, then check for remaining local work.
Other projects and saved research data must remain intact.

```bash
pharos stop <project>                 # finish current worker rounds, then stop
pharos stop <project> --force         # stop worker process groups immediately
```

Services have `down` commands, and active paper sections have
`pharos paper --project <project> stop <section>`. Restart the `pharos-keep`
patrol without that project first; otherwise it restarts the main session,
services, and workers.

After a host restart, load the environment, run `pharos doctor`, and restart
the services and main session for each project you intend to resume, then the
patrol over those projects.
`pharos start <project>` resumes workers from saved assignments and memory.
Preserve project folders and deployment logs when retiring a run.

## Diagnostics

| Symptom | Check |
| --- | --- |
| No facts appearing | `pharos verify status <project>` and its service log |
| Worker errors or inactivity | Worker round logs and `pharos check-codex` |
| A service reports `foreign` | Another process answered on its port; verify ownership before changing it |
| Rendering or literature retrieval fails | `pharos doctor --probe` and the returned error |

With API authentication, `doctor` and `check-codex` make live backend requests.
To change a verify port, stop that service first and use
`pharos verify port <project> <port>`.
`scripts/keep-projects.sh` requires `jq` and tmux. Every two minutes it starts a
missing main session, sends `/goal resume` when the footer shows `Goal stalled`,
brings up a stopped verify service, index service, or monitor, and restarts dead
or stuck worker loops; it also runs `pharos evaluate` every four hours and
`pharos new-directions` once a day. Its log is `runtime/logs/keep-projects.log`.
There is no bundled web dashboard.

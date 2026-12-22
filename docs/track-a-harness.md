# Track A performance harness

Runs the study's Appendix C protocol against a live deployment and writes CSV files for Jamovi.
The code is in `backend/palestrix/evaluation/`.

## What it does

1. **Idle baseline.** With no instance active, samples the host's processor and memory for 30 minutes.
2. **Twenty replicates.** Four scenarios, five replicates each, in one shuffled order. The seed is
   recorded, so the order can be reproduced.
3. **Before each replicate**, waits until no instance is active and the host is back at the baseline.
4. **During each replicate**, launches labs through the public API as evaluation students, samples
   the host and containers, then waits for every lab to reach its time limit and be reclaimed.

| Scenario | Launches |
|---|---|
| `single-sequential` | One tenant, one lab at a time, each ready before the next starts |
| `single-concurrent` | One tenant, all labs at the same moment |
| `multitenant-concurrent` | Several tenants, all labs at the same moment |
| `quota-ceiling` | One tenant, more labs than its quota, at the same moment. The extra launches must be refused by the instance quota |

## How the latencies are measured

Both come only from timestamps the server stored, so client and network delay cannot affect them.

| Latency | From | To |
|---|---|---|
| Provisioning | The API accepts the launch (`instances.created_at`) | The log line that reports the instance running |
| Reclamation | The recorded expiry (`instances.expires_at`) | The reaper has destroyed it and freed the quota (`instances.destroyed_at`) |

**Reclamation includes waiting for the next reaper pass**, up to `PALESTRIX_REAPER_INTERVAL_SECONDS`
(60 by default). The manifest records the interval; state it next to the figures.

## Running it

Run it on the machine that runs the API, from `backend/`, with the same `.env`: it reads timestamps
from the platform's database. The measured host needs `sysstat`.

1. Set up the deployment with [`backend/evaluation.env.example`](../backend/evaluation.env.example).
2. Publish the lab to be measured, with a maximum time limit of at least `ttl_minutes`.
3. Copy [`backend/track-a.example.toml`](../backend/track-a.example.toml) to `track-a.toml` and edit it.
   **The workload sizes in it are placeholders. Set them to what Appendix C states.**
4. Check the setup. This takes seconds and launches nothing:

   ```bash
   python -m palestrix.evaluation.track_a check --config track-a.toml
   ```

5. Run it when nobody else is using the platform:

   ```bash
   python -m palestrix.evaluation.track_a run --config track-a.toml
   ```

Expect about 7 hours per adapter with the default settings, because each replicate waits out a real
15-minute lab. If a run is interrupted, continue it with `--resume track-a-results/in-progress/<run>`.
Do Docker and Proxmox VE as two separate runs.

The harness creates tenants `track-a-1`, `track-a-2` and so on, with students that cannot sign in.
They stay afterwards, so every instance id in the results can still be looked up.

## Reference or quarantine

A run ends up in `reference/` only if all of these hold. Otherwise it goes to `quarantine/`, the
reasons are in `manifest.json`, and every CSV row says `quarantine`.

- The adapter that served the labs is Docker or Proxmox VE, and is the one the config names. The demo
  provider and any VirtualBox adapter are never accepted (PLAN.md G-11).
- `hardening.production_readiness()` has no findings (Redis, PostgreSQL, MinIO, reaper, HTTPS).
- All four scenarios, at least five replicates, and at least a 30-minute baseline.
- Every replicate is valid: the host was idle first, nothing failed, exactly the expected launches
  were refused, everything was reclaimed, and sampling never stopped.

## Output

| File | One row per |
|---|---|
| `instances.csv` | Launch, including refused ones: scenario, replicate, tenant, instance id, all timestamps, both latencies |
| `replicates.csv` | Replicate: mean, median and maximum of each latency and of host load |
| `descriptives.csv` | Scenario and latency: n, mean, median, SD, quartiles |
| `host_samples.csv`, `container_samples.csv` | Utilisation sample |
| `manifest.json` | The run: settings, seed, baseline, host specification, problems |

Every CSV row carries the run id, grade, adapter and host.

**`descriptives.csv` has two levels.** `instance` rows pool all labs. `replicate` rows summarise one
median per replicate. Labs launched together share the same host at the same moment, so they are not
independent observations; use the `replicate` rows where the number of independent runs matters.

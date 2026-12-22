# Track A performance harness

Runs the study's Appendix F protocol against a live deployment and writes CSV files for Jamovi.
The code is in `backend/palestrix/evaluation/`.

## What it does

1. **Idle baseline.** With no instance active, samples the host's processor and memory, and
   any containers, for 30 minutes.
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

In `multitenant-concurrent` the harness also confirms isolation, as Table F1 asks. Once the labs are up,
one lab per tenant tries to open a connection to a lab of every other tenant, at its own address and at
the address students use. Each lab first connects to itself, because a blocked result proves nothing if
the probe does not work. A connection that gets through invalidates the replicate.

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

The reference workstation already has its settings: [`docker.toml`](../deploy/track-a/docker.toml) and
[`proxmox.toml`](../deploy/track-a/proxmox.toml). For another deployment:

1. Set up the deployment with [`backend/evaluation.env.example`](../backend/evaluation.env.example).
2. Publish the lab to be measured, with a maximum time limit of at least `ttl_minutes`.
3. Copy [`backend/track-a.example.toml`](../backend/track-a.example.toml) to `track-a.toml` and edit it.
   **The paper names the scenarios but not the workload sizes.** Decide them, and state them in the paper.
4. Let the harness read the measured host. Run
   [`deploy/track-a/measured-host.sh`](../deploy/track-a/measured-host.sh) there with the platform's public
   key. The key can take measurements and do nothing else.
5. For a Proxmox run, give every evaluation tenant's VLAN a gateway and DHCP
   ([lab-networking.md](lab-networking.md)), or the labs never get an address. On the reference
   workstation, [`deploy/track-a/tenant-networks.sh`](../deploy/track-a/tenant-networks.sh) does it.
6. Check the setup. This takes seconds and launches nothing:

   ```bash
   python -m palestrix.evaluation.track_a check --config track-a.toml
   ```

7. Run it when nobody else is using the platform:

   ```bash
   python -m palestrix.evaluation.track_a run --config track-a.toml
   ```

Expect about 7 hours per adapter with the default settings, because each replicate waits out a real
15-minute lab. If a run is interrupted, continue it with `--resume track-a-results/in-progress/<run>`.
Do Docker and Proxmox VE as two separate runs.

The harness creates tenants `track-a-1`, `track-a-2` and so on, with students that cannot sign in. It
archives the tenants when it stops, and the next run brings them back. Everything stays on record, so
every instance id in the results can still be looked up.

While a run is going there is more than one active tenant, so people who register are not placed in the
class tenant automatically. Set `PALESTRIX_DEFAULT_TENANT_ID`, or keep registration for another day.

## Which machine is measured

| Run | Measured host | Why |
|---|---|---|
| Proxmox VE | The hypervisor | It runs the lab VMs |
| Docker | The Docker host, a VM on the same workstation | It runs the containers. Seen from the hypervisor, a VM keeps the memory it once used, so finished labs would never show as freed |

The two hosts have different sizes, so do not compare their percentages with each other. The paper already
reports them separately. The manifest and every CSV row name the host; its `virtual` field shows that the
Docker host is a VM.

## Reference or quarantine

A run ends up in `reference/` only if all of these hold. Otherwise it goes to `quarantine/`, the
reasons are in `manifest.json`, and every CSV row says `quarantine`.

- The adapter that served the labs is Docker or Proxmox VE, and is the one the config names. The demo
  provider and any VirtualBox adapter are never accepted (PLAN.md G-11).
- `hardening.production_readiness()` has no findings (Redis, PostgreSQL, MinIO, reaper, HTTPS).
- All four scenarios, at least five replicates, and at least a 30-minute baseline.
- Every replicate is valid: the host was idle first, nothing failed, every lab lived out its time limit, exactly the expected launches
  were refused, everything was reclaimed, and sampling never stopped.

## Output

| File | One row per |
|---|---|
| `instances.csv` | Launch, including refused ones: scenario, replicate, tenant, instance id, all timestamps, both latencies |
| `replicates.csv` | Replicate: mean, median and maximum of each latency, and host load with its percentage above idle |
| `descriptives.csv` | Scenario and measure: n, mean, median, SD, quartiles, minimum, maximum |
| `baseline.csv` | The idle baseline: processor, memory and containers |
| `isolation.csv` | Connection tried between two tenants' labs, and whether it got through |
| `host_samples.csv`, `container_samples.csv` | Utilisation sample |
| `manifest.json` | The run: settings, seed, baseline, host specification, problems |

Every CSV row carries the run id, grade, adapter and host.

**Percentage above idle** is `(mean - baseline) / baseline x 100`. On a nearly idle machine the processor
baseline is close to zero, so a small load gives a very large percentage. Report the plain figure beside it.

**`descriptives.csv` has two levels.** `instance` rows pool all labs. `replicate` rows summarise one
median per replicate. Labs launched together share the same host at the same moment, so they are not
independent observations; use the `replicate` rows where the number of independent runs matters.

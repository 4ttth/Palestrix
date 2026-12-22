# The paper against the platform

Checked on 2026-12-22 against the capstone paper (98 pages, "GROUP 1 Title 1"). Page numbers are the
paper's. Change either the paper or the platform wherever a row says **Differs**.

## Matches

| Paper | Page | Where it is |
|---|---|---|
| Ephemeral VMs and containers with a time limit; reaper frees quota | 14, 50 | `orchestration/`, tested on the Proxmox host |
| Quota names what blocked the launch: instances, vCPU, memory | 50 | `api/instances.py` |
| Launch refused when the host's memory is spoken for; memory never overcommitted | 55 | `check_host_memory` |
| Students see their place in line in the log stream | 55 | `orchestration/queue.py` |
| Lab VMs: fixed memory, processor limit, lower weight than the platform | 55-56 | `proxmox_lab_cpuunits`, `proxmox_lab_cpulimit_per_vcpu` |
| Containers: memory and processor limits, no traffic between containers | 49, 55 | `orchestration/docker.py`, on its own VM: [docker-lab-host.md](docker-lab-host.md) |
| Reconciliation, so an orphaned machine cannot hold capacity | 50 | All adapters, Proxmox included |
| Teacher launches labs for the section before an exam | 56 | Course manager, "Start a lab for the class" |
| Palestras: append-only, daily caps, solve-scaled awards, first blood, streaks | 50 | `gamification.py` |
| Four seeded categories tied to NICE v2.2.0 roles | 51-53 | `seed_challenges.py` |
| Sandbox: static analysis, monitored detonation, ATT&CK verdict, timeline, admin-only export | 20, 61 | `sandbox-coordinator/`, tested on a real Windows VM |
| Passkeys first, Argon2 passwords as fallback; role-based access | 21 | `api/auth.py`, `rbac.py` |
| Tenants with their own VLAN, subnet and quota | 20 | `tenancy/` |
| Canvas through LTI 1.3: roster and grades | 22 | `integrations/canvas.py`, tested against a mock |
| Production boot guard | 62 | `hardening.py` |
| Track A: scenarios, five shuffled replicates, idle baseline and percentage above it, isolation check, traceable records | 34-36, 41, 94-95 | [track-a-harness.md](track-a-harness.md) |
| Exporting results (AF-19) | 93 | Gradebook CSV, Track A CSV files |

## Differs: the platform lacks what the paper says

| Paper | Page | Today |
|---|---|---|
| One installation script that asks for the domain, Proxmox address and token | 63 | Does not exist; installing follows a long manual runbook |
| Services started from container definitions in the repository | 63 | No Compose file |
| An AWS template in the repository, and a schedule that stops the lab host | 64, 67 | Neither exists |
| User manuals for students, teachers and administrators | 18 | Only course and user management is written |
| Team-based labs (AF-14) | 93 | Not built: every lab and CTF entry is individual |
| Instructor and trainee analytics (AF-17, AF-18) | 93 | Partial: gradebook, dashboard and leaderboards, no analytics screen |

## Differs: the paper needs a decision or an edit

- **Sandbox during the study (46).** The paper says it will use the simulated detonator and that nothing
  is executed. The live site now runs samples in a real Windows VM. Either empty
  `PALESTRIX_SANDBOX_COORDINATOR_URL` for the study, or revise that section.
- **Participant names (45).** The paper says no participant name persists in the database. Canvas sign-in and
  roster sync store the name and email Canvas sends. Use study-issued accounts, or revise.
- **ZFS (55, 59).** The reference host uses LVM-thin on hardware RAID. Linked clones work the same way.
- **MinIO (17, 57).** The host runs Garage, which speaks the same S3 protocol, because MinIO's server
  downloads were withdrawn.
- **Appendix references.** Page 38 places the capability criteria in Appendix C; they are in Appendix E.
- **Expert panel.** Page 25: two cybersecurity, one networking, one software engineering, one web
  development. Appendix A (76): two cybersecurity, one systems or network, two software engineers.
- **Instruments.** Pages 28-33 describe one acceptability questionnaire for all three groups. Appendices A to C
  describe a separate instrument for each group.
- **Track A workload sizes (35, 94).** The paper says "a fixed count" and "two or more tenants" without numbers.
  State the ones used in `deploy/track-a/*.toml`.
- **Track A's Docker host.** Docker runs in its own VM, so that run's processor and memory figures describe the VM.
  Give its specification beside the workstation's.
- **Three scenarios or four.** Page 35 says three workload scenarios; Table F1 lists four, counting the
  sequential and concurrent runs separately. The harness follows Table F1.

## Not proven yet

- Launching, authoring and grading a lab through the live website, signed in.
- Canvas against a real Canvas server.
- A class of 40 at once. Two simultaneous labs took about a minute on the Proxmox host.

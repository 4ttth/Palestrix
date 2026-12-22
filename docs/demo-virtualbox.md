# Demonstrating VM labs on a laptop with VirtualBox

> **This path produces no reportable performance data.** Proxmox VE is the reference deployment.
> The Track A harness quarantines every run served by this adapter (PLAN.md G-11).

Use it to show the platform end to end on modest hardware: launch, quota refusal, time limit,
automatic clean-up. Labs are real VMs, cloned per student and deleted afterwards.

## What it does and does not show

| | Proxmox VE | VirtualBox demo |
|---|---|---|
| Tenant isolation | VLAN tag on a trunk bridge | One VirtualBox internal network per tenant. **No VLAN**, so tenants show none |
| How a student connects | Over the lab network | SSH to `127.0.0.1` on a forwarded port, from the laptop itself |
| Desktop labs | Yes | No, SSH labs only |
| Automatic checking of lab files | Yes | No; checks report as unavailable |
| Lab authoring | Yes | No |

Each VM also has a NAT card, which carries the forwarded SSH port. It gives the lab outbound
internet access, unlike the sealed lab network of the reference deployment.

## Before you start

- VirtualBox 7 (tested with 7.2.8), on the same machine as the API.
- About 2 GB of free memory per lab you intend to run at once.
- The backend installed as in the [README](../README.md).

## 1. Prepare the template VM

1. In VirtualBox, create a small Linux VM named `debian12-lab`: one processor, 1 GB of memory, no
   desktop. Install an SSH server and create the student account that `PALESTRIX_LAB_SSH_USERNAME`
   and `PALESTRIX_LAB_SSH_PASSWORD` name.
2. Set its first network card to get an address by DHCP. The adapter assigns the cards itself.
3. Shut it down and take a snapshot named `base`. With a snapshot, each lab shares the template's
   disk and is ready much sooner.

Do not name your own VMs `palestrix-lab-` followed by a number. The platform uses those names.

## 2. Configure

In `backend/.env`:

```bash
PALESTRIX_VIRTUALBOX_ENABLED=true
PALESTRIX_VIRTUALBOX_SNAPSHOT=base
# Windows only, unless VBoxManage is on the PATH:
PALESTRIX_VIRTUALBOX_BINARY=C:\Program Files\Oracle\VirtualBox\VBoxManage.exe
```

Leave `PALESTRIX_PROXMOX_HOST` unset. The API refuses to start with both, because both serve VM labs.

On a Windows laptop also keep `PALESTRIX_QUEUE_BACKEND=inline`: the Redis worker needs Linux or
macOS. A launch then blocks its own request until the VM is up.

Set this before creating tenants. A tenant created earlier keeps the VLAN number it was given, which
this path does not enforce.

## 3. Start and publish the lab

1. Run `python -m palestrix.seed`, then start the API and the frontend.
2. In the admin console, run the provider check. It should name VirtualBox and its version.
3. As the teacher, publish a lab of kind VM with `debian12-lab` as its VM template, 1 processor and
   1 GB of memory, with a 15-minute time limit.

## 4. Walkthrough

1. **Launch.** As a student, launch the lab and follow the log: clone, network, start, ready.
2. **Connect** with the SSH command on the lab page.
3. **Quota.** Launch until refused. The message names the quota that blocked it.
4. **Isolation.** As a student of a second tenant, launch the same lab. The two VMs are on different
   internal networks and cannot reach each other there.
5. **Clean-up.** Let the time limit pass. The reaper deletes the VM within a minute, and the quota is
   free again. It is gone from the VirtualBox window too.

## If something goes wrong

| Message | Cause |
|---|---|
| `no VirtualBox VM named '...' to clone` | The lab's VM template does not match a VM name, or the API runs as a different user than the one who created the VM |
| `the guest's SSH did not answer` | The template has no SSH server, or the first card does not use DHCP. On a slow laptop raise `PALESTRIX_VIRTUALBOX_BOOT_TIMEOUT_SECONDS` (180 by default) |
| `both set, and both adapters serve VM labs` | Unset `PALESTRIX_PROXMOX_HOST` or turn VirtualBox off |

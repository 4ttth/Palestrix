# The Docker lab host

Container labs run on their own VM, never beside the platform. Lab containers are vulnerable on
purpose, and containers share a kernel, so the machine that runs them is treated as one a student may
eventually break into.

## What runs where

| | Live site |
|---|---|
| VM | 204 `docker-labs`, Debian 13, 8 vCPU, 16 GB, 80 GB, starts with the host |
| Control address | `10.0.10.60` on `plxmgmt`. SSH from the platform and the Proxmox host only |
| Lab address | `10.24.0.10` on `vmbr1`, VLAN 100. Container ports open here, reached over NetBird |
| Platform to Docker | `DOCKER_HOST=ssh://docker-labs`, as user `labs`, whose key opens the Docker API and nothing else |

A container can answer students and do nothing more. It has no connection to other labs, to its own
VM, to the platform, to the Proxmox host, to the office network or to the internet. Only image builds
reach the internet, and never private addresses. The rules load before Docker starts, and Docker does
not start without them.

If a container is escaped, the Proxmox host also drops new connections from this VM to itself, the
office network and the VPN (`palestrix-lab-firewall.sh`). The VM can still reach the platform's web
ports and SSH port, which are protected as they are from anyone else.

## Building it

1. Create a VM from the Debian 13 cloud image with two network cards: one on the platform's network
   with the default route, one on the lab VLAN with a fixed address outside the DHCP range.
2. Wait for `cloud-init status --wait`: the first start installs updates.
3. On the platform's machine, install `docker-ce-cli` and `docker-buildx-plugin`, and create a key for
   the service user: `ssh-keygen -t ed25519 -f ~/.ssh/docker_labs`.
4. On the new VM, as root, run [`deploy/docker-lab-host/setup.sh`](../deploy/docker-lab-host/setup.sh)
   with the addresses and the public key. It is safe to run again.
5. On the platform's machine, add the host to the service user's `~/.ssh/config` and its key to
   `known_hosts`, read from the VM's console rather than over the network:

   ```
   Host docker-labs
     HostName 10.0.10.60
     User labs
     IdentityFile ~/.ssh/docker_labs
     IdentitiesOnly yes
     StrictHostKeyChecking yes
   ```

   Do not turn on `ControlPersist`: the platform waits for the shared connection to close, and every
   Docker command then takes minutes.
6. Set these in the backend's `.env` and restart the API and the worker:

   ```
   PALESTRIX_DOCKER_ENABLED=true
   PALESTRIX_DOCKER_HOST=ssh://docker-labs
   PALESTRIX_DOCKER_HOST_ADDRESS=10.24.0.10
   PALESTRIX_DOCKER_RESERVED_RAM_GB=2
   PALESTRIX_DOCKER_TENANT_SUBNETS=false
   ```

   Tenant subnets are off because the VM's lab address is inside the tenant's own range. Docker picks
   private ranges for the bridges instead, and there is still one bridge per tenant.

Then use **Admin, Infrastructure, Test connection**.

## Publishing a container lab

- Upload a `.zip`, `.tar` or `.tar.gz` with a `Dockerfile`, at the top or inside a project folder.
  An archive without one is refused when you publish. `docker-compose.yml` is ignored: a lab is one
  container.
- `EXPOSE` the port students use. 22 gives them an SSH command, 80, 443, 3000, 5000, 8000, 8080, 8443
  and 8888 a link, and 5900 a desktop address. With several, SSH wins, or the desktop in a GUI lab.
- For SSH, the image must create the user `student`, with the password shown to students.
- The container gets the vCPU and memory the lab declares, with no swap and at most 512 processes.
- The image is built at the first launch, so launch a new lab once yourself before class.
- Labs have no internet. Install everything in the `Dockerfile`.

## Limits

- About 13 labs of 1 GB run at once. For a class of 40, give the VM 44 GB:
  `qm set 204 --memory 45056`, then restart it.
- Container ports of every tenant share one address, so students of one tenant can reach another
  tenant's published ports if NetBird routes them there. The containers stay separate.

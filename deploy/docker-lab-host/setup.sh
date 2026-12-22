#!/bin/bash
# Turns a fresh Debian 13 VM into the machine that runs container labs
# (docs/docker-lab-host.md). Run as root, on that VM only. Safe to run again.
#
#   LAB_IP=10.24.0.10 PLATFORM_IP=10.0.10.12 ADMIN_IP=10.0.10.1 \
#     PLATFORM_KEY="ssh-ed25519 ..." ./setup.sh
#
# LAB_IP        this VM's address on the lab network; container ports open here
# PLATFORM_IP   the platform, which may drive Docker over SSH
# ADMIN_IP      where administrators log in from, e.g. the Proxmox host
# PLATFORM_KEY  public key of the platform's service user
# DNS           resolvers for image builds (default 1.1.1.1,8.8.8.8)
set -euo pipefail
: "${LAB_IP:?}" "${PLATFORM_IP:?}" "${ADMIN_IP:?}" "${PLATFORM_KEY:?}"
DNS=${DNS:-1.1.1.1,8.8.8.8}
LAB_IF=$(ip -o -4 addr show | awk -v ip="$LAB_IP" '$4 ~ "^" ip "/" {print $2; exit}')
WAN_IF=$(ip route show default | awk '{print $5; exit}')
[ -n "$LAB_IF" ] && [ -n "$WAN_IF" ] && [ "$LAB_IF" != "$WAN_IF" ] || { echo "needs a lab interface and a separate default route" >&2; exit 1; }

# The daemon's rules must exist before a container can, so configure first.
install -d /etc/docker
cat > /etc/docker/daemon.json <<JSON
{
  "dns": ["${DNS//,/\", \"}"],
  "userland-proxy": false,
  "live-restore": true,
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "2" },
  "default-address-pools": [{ "base": "172.20.0.0/14", "size": 24 }],
  "default-network-opts": { "bridge": { "com.docker.network.bridge.host_binding_ipv4": "$LAB_IP" } }
}
JSON

if ! command -v docker >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -yq ca-certificates curl iptables qemu-guest-agent unattended-upgrades
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $VERSION_CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin
fi

# Containers answer students and nothing else. A lab may be fully compromised,
# so from a container: no new connection to this VM, to the platform, to other
# labs, or to the internet. Only image builds (docker0) reach the internet, and
# not private addresses.
cat > /usr/local/sbin/lab-docker-firewall <<SH
#!/bin/sh
set -e
iptables -w -N DOCKER-USER 2>/dev/null || true
iptables -w -F DOCKER-USER
r() { iptables -w -A DOCKER-USER "\$@"; }
r -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
r -i $LAB_IF ! -o $WAN_IF -j RETURN
for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16; do
  r -i docker0 -d \$net -j DROP
done
r -i docker0 -o $WAN_IF -j RETURN
r -j DROP

iptables -w -N LAB-INPUT 2>/dev/null || true
iptables -w -F LAB-INPUT
i() { iptables -w -A LAB-INPUT "\$@"; }
i -i lo -j ACCEPT
i -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
i -p icmp --icmp-type echo-request -i $LAB_IF -j ACCEPT
i -p icmp --icmp-type echo-request -i $WAN_IF -j ACCEPT
i -i $WAN_IF -s $PLATFORM_IP,$ADMIN_IP -p tcp --dport 22 -j ACCEPT
i -j DROP
iptables -w -C INPUT -j LAB-INPUT 2>/dev/null || iptables -w -I INPUT 1 -j LAB-INPUT
SH
chmod 755 /usr/local/sbin/lab-docker-firewall
cat > /etc/systemd/system/lab-docker-firewall.service <<'UNIT'
[Unit]
Description=Container lab isolation rules
Before=docker.service
PartOf=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/lab-docker-firewall
[Install]
WantedBy=multi-user.target docker.service
UNIT
# Docker does not start without its rules.
install -d /etc/systemd/system/docker.service.d
printf '[Unit]\nRequires=lab-docker-firewall.service\nAfter=lab-docker-firewall.service\n' > /etc/systemd/system/docker.service.d/firewall.conf
printf 'net.ipv6.conf.all.disable_ipv6=1\nnet.ipv6.conf.default.disable_ipv6=1\n' > /etc/sysctl.d/60-labs.conf
sysctl -q --system

# The platform's key opens the Docker API and nothing else.
id labs >/dev/null 2>&1 || useradd -m -s /bin/sh labs
usermod -aG docker labs
install -d -m 700 -o labs -g labs /home/labs/.ssh
echo "restrict,command=\"docker system dial-stdio\" $PLATFORM_KEY" > /home/labs/.ssh/authorized_keys
chown labs:labs /home/labs/.ssh/authorized_keys
chmod 600 /home/labs/.ssh/authorized_keys
printf 'PasswordAuthentication no\nMaxSessions 100\nMaxStartups 50:30:100\n' > /etc/ssh/sshd_config.d/10-labs.conf
systemctl reload ssh

systemctl daemon-reload
systemctl enable -q lab-docker-firewall docker
systemctl start qemu-guest-agent || true  # only on a VM with an agent port
systemctl restart lab-docker-firewall docker
docker version --format 'docker {{.Server.Version}} ready, ports on '"$LAB_IP"

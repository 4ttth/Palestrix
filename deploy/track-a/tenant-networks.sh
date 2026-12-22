#!/bin/bash
# Gives the three Track A tenants a network on the Proxmox host: a gateway and
# DHCP on VLANs 101-103 (docs/lab-networking.md). A Proxmox run needs it, a
# Docker run does not. Run as root on the Proxmox host. Safe to run again.
#
# To undo it after the study:
#   ifdown vmbr1.101 vmbr1.102 vmbr1.103
#   rm /etc/network/interfaces.d/track-a /etc/dnsmasq.d/track-a.conf
#   systemctl restart dnsmasq
set -euo pipefail
FIREWALL=/usr/local/sbin/palestrix-lab-firewall.sh

# First keep tenants apart, so the new networks never exist without it: a host
# with a gateway in every tenant network would route between them.
if ! grep -q 'vmbr1.+' "$FIREWALL"; then
  cp -p "$FIREWALL" "$FIREWALL.bak-track-a"
  printf '%s\n' '# This host has a gateway in every tenant network and would route between them.' \
    'add FORWARD 1 -i vmbr1.+ -o vmbr1.+ -j DROP' >> "$FIREWALL"
fi
sh "$FIREWALL"

: > /etc/network/interfaces.d/track-a
: > /etc/dnsmasq.d/track-a.conf
for n in 1 2 3; do
  printf 'auto vmbr1.10%s\niface vmbr1.10%s inet static\n        address 10.24.%s.1/24\n\n' $n $n $n >> /etc/network/interfaces.d/track-a
  printf 'interface=vmbr1.10%s\ndhcp-range=set:t10%s,10.24.%s.50,10.24.%s.250,255.255.255.0,12h\ndhcp-option=tag:t10%s,3,10.24.%s.1\n' $n $n $n $n $n $n >> /etc/dnsmasq.d/track-a.conf
done
for n in 1 2 3; do ifup vmbr1.10$n; done
dnsmasq --test
systemctl restart dnsmasq
ip -br -4 address | grep vmbr1

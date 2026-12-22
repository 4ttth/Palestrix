#!/bin/bash
# Lets the Track A harness read processor and memory use from this machine, and
# nothing else (docs/track-a-harness.md). Run as root on the machine that runs
# the labs. Safe to run again.
#
#   PLATFORM_KEY="ssh-ed25519 ..." ./measured-host.sh
#
# To undo it after the study: userdel -r track-a; rm /usr/local/bin/track-a-probe
set -euo pipefail
: "${PLATFORM_KEY:?}"
command -v sar >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends sysstat

# The key runs this whatever command it asks for. The harness sends the scripts
# in palestrix/evaluation/sampling.py; only their interval and count are used.
cat > /usr/local/bin/track-a-probe <<'PROBE'
#!/bin/sh
export LC_ALL=C
asked=${SSH_ORIGINAL_COMMAND:-}
numbers=$(printf '%s' "$asked" | sed -n 's/.*sar -o "$d\/sa" \([0-9]\{1,4\}\) \([0-9]\{1,4\}\) .*/\1 \2/p' | head -1)
if [ -n "$numbers" ]; then
  d=$(mktemp -d) && trap 'rm -rf "$d"' EXIT
  sar -o "$d/sa" $numbers >/dev/null && sadf -d -U "$d/sa" -- -u && sadf -d -U "$d/sa" -- -r
  exit
fi
case $asked in *'hostname=$(hostname)'*) ;; *) echo "track-a-probe: not a measurement" >&2; exit 1 ;; esac
echo "hostname=$(hostname)"
echo "os=$(. /etc/os-release; echo "$PRETTY_NAME")"
echo "kernel=$(uname -r)"
echo "cpu_model=$(lscpu | sed -n 's/^Model name: *//p' | head -1)"
echo "cpu_threads=$(nproc)"
echo "mem_total_kb=$(sed -n 's/^MemTotal: *\([0-9]*\).*/\1/p' /proc/meminfo)"
echo "root_fs=$(df -PT / | awk 'NR==2 {print $2, $3 " KiB"}')"
echo "virtual=$(systemd-detect-virt || true)"
echo "proxmox=$(dpkg-query -W -f '${Version}' pve-manager 2>/dev/null || true)"
echo "docker=$(command -v docker >/dev/null && docker --version || true)"
echo "sysstat=$(sar -V 2>&1 | head -1)"
echo "clock=$(date +%s)"
PROBE
chmod 755 /usr/local/bin/track-a-probe

id track-a >/dev/null 2>&1 || useradd -m -s /bin/sh track-a
install -d -m 700 -o track-a -g track-a /home/track-a/.ssh
echo "restrict,command=\"/usr/local/bin/track-a-probe\" $PLATFORM_KEY" > /home/track-a/.ssh/authorized_keys
chown track-a:track-a /home/track-a/.ssh/authorized_keys
chmod 600 /home/track-a/.ssh/authorized_keys
echo "track-a-probe ready on $(hostname)"

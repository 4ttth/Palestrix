"""The server half of the authoring noise filter (roadmap D1).

``NOISE_PATTERNS`` must equal ``labs/authoring/noise-paths.txt``, which the
guest's ``palestrix-manifest`` reads; ``tests/test_authoring.py`` fails if they
drift. The guest prunes these paths while walking the disk; the server
re-filters every manifest row anyway, so a stale guest script cannot leak
noise into a rubric.
"""

import re
from functools import lru_cache

NOISE_PATTERNS = (
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/tmp",
    "/var/tmp",
    "/var/cache",
    "/var/log",
    "/var/lib/apt",
    "/var/lib/dpkg",
    "/var/lib/systemd",
    "/var/lib/cloud",
    "/var/backups",
    "/root/.cache",
    "/home/*/.cache",
    "/home/*/.bash_history",
    "/root/.bash_history",
    "/etc/ld.so.cache",
    "/boot",
    "/etc/machine-id",
    "/var/lib/dbus/machine-id",
    "/etc/ssh/ssh_host_*",
)


@lru_cache
def _compiled() -> re.Pattern:
    parts = [re.escape(p).replace(r"\*", "[^/]*") for p in NOISE_PATTERNS]
    return re.compile(r"^(?:" + "|".join(parts) + r")(?:/.*)?$")


def is_noise(path: str) -> bool:
    """True when ``path`` is, or sits under, a noise pattern."""
    return bool(_compiled().match(path))

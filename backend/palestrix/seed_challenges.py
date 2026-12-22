"""The demonstration tenant's challenges: one per category the study commits to
(digital forensics, cryptography, networking, reverse engineering), each tied to
the NICE Framework v2.2.0 work role and statements of the paper's Table 1.

Each is solvable from its description alone, so every evaluation participant
gets the same task with nothing to download. The puzzles are generated from the
flags, and tests/test_seed_challenges.py solves each one the way a student
would, so a description can never drift from its answer.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass


@dataclass(frozen=True)
class SeedChallenge:
    title: str
    category: str
    points: int
    award: int
    flag: str
    nice: str
    description: str


def _dump(data: bytes) -> str:
    """Bytes the way ``xxd`` prints them."""
    lines = []
    for at in range(0, len(data), 16):
        row = data[at:at + 16]
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        lines.append(f"{at:08x}: {row.hex(' ', 2):<39}  {text}")
    return "\n".join(lines)


FORENSICS_FLAG = "CLCTF{t1mestamps_l1e}"
CRYPTO_FLAG = "CLCTF{x0r_is_n0t_a_vault}"
NETWORK_FLAG = "CLCTF{b4sic_is_n0t_encrypted}"
REVERSE_FLAG = "CLCTF{r3ad_it_backwards}"

# A JPEG header with a comment segment: 0xFFFE, two length bytes, then the text
# in reverse, so reading the ASCII column alone is not quite enough.
_comment = FORENSICS_FLAG[::-1].encode()
_jpeg = (
    bytes.fromhex("ffd8ffe000104a46494600010101004800480000")
    + b"\xff\xfe" + (len(_comment) + 2).to_bytes(2, "big") + _comment
    + bytes.fromhex("ffdb004300080606070605080707070909080a0c14")
)

_KEY = b"HAU"
_cipher = bytes(b ^ _KEY[i % len(_KEY)] for i, b in enumerate(CRYPTO_FLAG.encode())).hex()

_basic = base64.b64encode(f"labadmin:{NETWORK_FLAG}".encode()).decode()

_expected = [(b ^ 0x2A) + i for i, b in enumerate(REVERSE_FLAG[::-1].encode())]

CHALLENGES = (
    SeedChallenge(
        "The Photo Remembers", "Digital Forensics", 150, 60, FORENSICS_FLAG,
        "Digital Forensics (PD-WRL-002): K0794, K0852, K0796, S0860",
        f"""An analyst recovered the first bytes of a JPEG from a wiped memory card. The
suspect says the picture was empty.

```
{_dump(_jpeg)}
```

A JPEG is a chain of segments. Each starts with `ff`, a type byte, and a two-byte
length that counts itself. Type `fe` holds a **comment**: text no photo viewer shows.

Find the comment. The suspect also turned it around.""",
    ),
    SeedChallenge(
        "Repeating Pad", "Cryptography", 200, 80, CRYPTO_FLAG,
        "Cryptography Competency Area (NF-COM-006): K0698, K0942",
        f"""This message was encrypted by XOR with a short key, repeated to cover the text:

```
{_cipher}
```

The bytes are written in hexadecimal. The key is **three capital letters**.

You already know how every flag begins. With XOR, plain text combined with the
matching encrypted bytes gives you the key.""",
    ),
    SeedChallenge(
        "Who Logged In", "Networking", 150, 60, NETWORK_FLAG,
        "Network Operations (IO-WRL-004): K0674, K0783, K0878, S0584, S0451",
        f"""A capture on the management network caught one request to a switch:

```
GET /admin/config HTTP/1.1
Host: 10.24.7.1
User-Agent: curl/8.5.0
Authorization: Basic {_basic}
Accept: */*
```

The administrator says the password was safe because it "looked encrypted".
Recover the password. It is the flag.""",
    ),
    SeedChallenge(
        "Checker", "Reverse Engineering", 250, 100, REVERSE_FLAG,
        "Defensive Cybersecurity (PD-WRL-001) and Threat Analysis (PD-WRL-006): K0842, K0851, K0916, S0651",
        f"""A program accepts one password. This is its checking routine, decompiled:

```
expected = {_expected}

def check(password):
    if len(password) != len(expected):
        return False
    for i, letter in enumerate(reversed(password)):
        if (ord(letter) ^ 0x2A) + i != expected[i]:
            return False
    return True
```

The password is the flag. Do not guess it: undo each step in the opposite order.""",
    ),
)

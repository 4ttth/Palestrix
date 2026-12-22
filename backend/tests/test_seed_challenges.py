"""Solve every seeded challenge from its description only, as a student would."""

import base64
import re

from palestrix.seed_challenges import CHALLENGES

BY_CATEGORY = {c.category: c for c in CHALLENGES}


def _block(category):
    return re.search(r"```\n(.*?)\n```", BY_CATEGORY[category].description, re.S)[1]


def test_the_four_categories_of_the_paper_with_their_nice_roles():
    assert set(BY_CATEGORY) == {"Digital Forensics", "Cryptography", "Networking", "Reverse Engineering"}
    for code, category in (("PD-WRL-002", "Digital Forensics"), ("NF-COM-006", "Cryptography"),
                           ("IO-WRL-004", "Networking"), ("PD-WRL-006", "Reverse Engineering")):
        assert code in BY_CATEGORY[category].nice
    for c in CHALLENGES:
        assert c.flag not in c.description, f"{c.title} gives its flag away"


def test_forensics():
    data = bytes.fromhex("".join(line[10:49].replace(" ", "") for line in _block("Digital Forensics").splitlines()))
    at = data.index(b"\xff\xfe")
    size = int.from_bytes(data[at + 2:at + 4], "big")
    assert data[at + 4:at + 2 + size][::-1].decode() == BY_CATEGORY["Digital Forensics"].flag


def test_cryptography():
    cipher = bytes.fromhex(_block("Cryptography"))
    key = bytes(a ^ b for a, b in zip(cipher, b"CLCTF{"))[:3]
    assert key.isalpha() and key.isupper()
    assert bytes(b ^ key[i % 3] for i, b in enumerate(cipher)).decode() == BY_CATEGORY["Cryptography"].flag


def test_networking():
    token = re.search(r"Basic (\S+)", _block("Networking"))[1]
    assert base64.b64decode(token).decode().split(":", 1)[1] == BY_CATEGORY["Networking"].flag


def test_reverse_engineering():
    program = _block("Reverse Engineering")
    scope = {}
    exec(program, scope)  # our own text, from seed_challenges.py
    answer = "".join(chr((n - i) ^ 0x2A) for i, n in enumerate(scope["expected"]))[::-1]
    assert scope["check"](answer) and answer == BY_CATEGORY["Reverse Engineering"].flag

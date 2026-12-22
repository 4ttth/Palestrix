"""Tell a domain name from a file name or a class name.

Strings such as ``notepad.exe`` and ``Net.Sockets.TcpClient`` have the shape of
a domain. This covers the endings nearly all real indicators use. A URL or a
DNS lookup is reported whatever its ending is.
"""

from __future__ import annotations

GENERIC = frozenset(
    "com net org info biz edu gov mil int name pro xyz top site online club shop store tech app dev cloud live life "
    "world today space website fun icu vip work click link download stream win bid loan men date racing review trade "
    "party science host press news blog email agency digital network systems solutions services support center "
    "company group global finance money bank ltd llc asia mobi tel travel jobs museum aero coop onion "
    "example test invalid".split()
)
# Two-letter endings that are nearly always a source or program file here.
FILE_ENDINGS = frozenset("cs js py sh so db lo".split())


def looks_like_domain(name: str) -> bool:
    labels = name.lower().strip(".").split(".")
    if len(labels) < 2 or not all(labels) or not any(c.isalpha() for c in labels[-2]):
        return False
    ending = labels[-1]
    return ending in GENERIC or (len(ending) == 2 and ending.isalpha() and ending not in FILE_ENDINGS)

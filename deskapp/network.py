"""Small, passive Windows network snapshot; no traffic generation or history.

Native API references:
https://learn.microsoft.com/windows/win32/api/netioapi/ns-netioapi-mib_if_row2
https://learn.microsoft.com/windows/win32/api/netioapi/nf-netioapi-getiftable2
https://learn.microsoft.com/windows/win32/api/netioapi/nf-netioapi-getnetworkconnectivityhint
"""
from __future__ import annotations

import ctypes as C
from functools import lru_cache
from dataclasses import dataclass
import os
import time

NETWORK_KEYS = frozenset({"network", "vpn", "rx", "tx"})
PHYSICAL_TYPES = frozenset({6, 71, 237, 243, 244})  # Ethernet, Wi-Fi, mobile broadband
VPN_NAMES = ("amnezia", "wireguard", "sara-george")
CONNECTIVITY = {1: "offline", 2: "local", 3: "internet", 4: "limited"}


@dataclass(frozen=True)
class Adapter:
    luid: int
    name: str
    description: str
    kind: int
    flags: int
    oper_status: int
    rx: int
    tx: int

    @property
    def physical_up(self):
        return (self.kind in PHYSICAL_TYPES and bool(self.flags & 1)
                and not self.flags & (2 | 16 | 32 | 128) and self.oper_status == 1)

    @property
    def vpn(self):
        text = (self.name + " " + self.description).casefold()
        return any(marker in text for marker in VPN_NAMES)


@dataclass(frozen=True)
class NetworkReading:
    state: str = "unknown"
    vpn: str = "не определён"
    rx_mbps: float | None = None
    tx_mbps: float | None = None


def vpn_state(adapters):
    """Report only a Windows tunnel adapter; router/PBR routing is not inferable here."""
    if adapters is None:
        return "не определён"
    matches = [a for a in adapters if a.vpn]
    if not matches:
        return "выключен"
    return "адаптер UP" if any(a.oper_status == 1 for a in matches) else "адаптер DOWN"


class RateSampler:
    """Track only equal sets of active physical adapters to avoid tunnel double counting
    and spikes from reconnects, counter resets, or long sleeping intervals."""
    def __init__(self):
        self.previous = None

    def update(self, adapters, state="unknown", now=None):
        at = time.monotonic() if now is None else now
        vpn = vpn_state(adapters)
        if adapters is None:
            self.previous = None
            return NetworkReading(state, vpn)
        # Exclude recognized VPN adapters even if a driver marks them as hardware.
        current = {a.luid: (a.rx, a.tx) for a in adapters if a.physical_up and not a.vpn}
        before = self.previous
        self.previous = (at, current)
        if not current or before is None:
            return NetworkReading(state, vpn)
        previous_at, previous = before
        seconds = at - previous_at
        if not 0.1 <= seconds <= 8 or current.keys() != previous.keys():
            return NetworkReading(state, vpn)
        drx = [current[k][0] - previous[k][0] for k in current]
        dtx = [current[k][1] - previous[k][1] for k in current]
        if min(drx + dtx) < 0:
            return NetworkReading(state, vpn)
        return NetworkReading(state, vpn, sum(drx)*8/seconds/1_000_000, sum(dtx)*8/seconds/1_000_000)

    def read(self):
        return self.update(read_adapters(), read_connectivity())


# The native structs use fixed-width Windows types, including 16-bit UTF-16 WCHAR.
class Guid(C.Structure):
    _fields_ = [("a", C.c_uint32), ("b", C.c_uint16), ("c", C.c_uint16), ("d", C.c_uint8 * 8)]


class IfRow(C.Structure):
    _fields_ = [
        ("luid", C.c_uint64), ("index", C.c_uint32), ("guid", Guid),
        ("alias", C.c_uint16 * 257), ("description", C.c_uint16 * 257),
        ("address_len", C.c_uint32), ("physical_address", C.c_uint8 * 32),
        ("permanent_address", C.c_uint8 * 32),
        *[(name, C.c_uint32) for name in ("mtu", "kind", "tunnel", "media", "physical_medium", "access", "direction")],
        ("flags", C.c_uint8), ("oper_status", C.c_uint32), ("admin_status", C.c_uint32),
        ("media_state", C.c_uint32), ("network_guid", Guid), ("connection_type", C.c_uint32),
        *[(name, C.c_uint64) for name in ("link_tx", "link_rx", "rx", "in_unicast", "in_nonunicast",
          "in_discards", "in_errors", "in_unknown", "in_unicast_octets", "in_multicast_octets", "in_broadcast_octets",
          "tx", "out_unicast", "out_nonunicast", "out_discards", "out_errors", "out_unicast_octets",
          "out_multicast_octets", "out_broadcast_octets", "out_queue")],
    ]


class IfTable(C.Structure):
    _fields_ = [("count", C.c_uint32), ("first", IfRow)]


class ConnectivityHint(C.Structure):
    _fields_ = [("level", C.c_uint32), ("cost", C.c_uint32), ("approaching", C.c_uint8),
                ("over", C.c_uint8), ("roaming", C.c_uint8)]


def _text(array):
    return bytes(array).decode("utf-16-le", errors="replace").partition("\0")[0]


def _adapter(row):
    return Adapter(row.luid, _text(row.alias), _text(row.description), row.kind, row.flags,
                   row.oper_status, row.rx, row.tx)


@lru_cache(maxsize=1)
def _iphelper():
    return C.WinDLL("iphlpapi.dll", use_last_error=True)


def read_adapters():
    if os.name != "nt":
        return None
    try:
        api = _iphelper()
        get = api.GetIfTable2
        get.argtypes, get.restype = [C.POINTER(C.c_void_p)], C.c_uint32
        free = api.FreeMibTable
        free.argtypes, free.restype = [C.c_void_p], None
        address = C.c_void_p()
        try:
            if get(C.byref(address)) != 0 or not address.value:
                return None
            count = C.c_uint32.from_address(address.value).value
            if count > 4096:
                return None
            start = address.value + IfTable.first.offset
            return [_adapter(IfRow.from_address(start + i*C.sizeof(IfRow))) for i in range(count)]
        finally:
            if address.value:
                free(address)
    except (OSError, AttributeError):
        return None


def read_connectivity():
    """Windows' aggregate connectivity hint (not an independent reachability test)."""
    if os.name != "nt":
        return "unknown"
    try:
        api = _iphelper()
        get = api.GetNetworkConnectivityHint
        get.argtypes, get.restype = [C.POINTER(ConnectivityHint)], C.c_uint32
        hint = ConnectivityHint()
        if get(C.byref(hint)) == 0:
            return CONNECTIVITY.get(hint.level, "unknown")
    except (OSError, AttributeError):
        pass
    return "unknown"

"""Read-only system widget data and formatting, independent of Tk."""
from dataclasses import dataclass
from datetime import datetime
import ctypes
import os
import re
import shutil

WIDGET_LABELS = {"cpu": "CPU", "ram": "RAM", "disk": "Свободно на диске", "vpn": "VPN · Windows",
                 "network": "Интернет · ОС", "rx": "↓ Мбит/с", "tx": "↑ Мбит/с", "clock": "Время"}
DEFAULT_WIDGETS = ("cpu", "ram", "disk", "vpn", "network", "rx", "tx", "clock")
WIDGET_REVISION = 2
NEW_NETWORK_WIDGETS = ("network", "rx", "tx")


def upgrade_widgets(values, revision):
    validated = validate_widgets(values)
    # Respect an intentionally hidden strip and existing order. Add new widgets once.
    if revision is None and validated:
        validated.extend(k for k in NEW_NETWORK_WIDGETS if k not in validated)
    return validated


def normalize_drive(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]:", value):
        raise ValueError("Укажите букву диска, например C:.")
    return value.upper()


def validate_widgets(values):
    if (not isinstance(values, list) or not all(isinstance(v, str) and v in WIDGET_LABELS for v in values)
            or len(set(values)) != len(values)):
        raise ValueError("Некорректный набор виджетов.")
    return list(values)


def fixed_drives():
    if os.name != "nt":
        return ["C:"]
    kernel = ctypes.windll.kernel32
    mask = kernel.GetLogicalDrives()
    return [f"{chr(65+i)}:" for i in range(26) if mask & (1 << i)
            and kernel.GetDriveTypeW(f"{chr(65+i)}:\\") == 3]  # DRIVE_FIXED only


@dataclass(frozen=True)
class DiskValue:
    free: int
    total: int


def disk_usage(drive):
    drive = normalize_drive(drive)
    if os.name != "nt" or drive not in fixed_drives():
        return None
    try:
        info = shutil.disk_usage(drive + "\\")
        return DiskValue(info.free, info.total)
    except OSError:
        return None


@dataclass
class Snapshot:
    cpu: int | None = None
    ram: int | None = None
    vpn: str = "не определён"
    disk: DiskValue | None = None
    clock: datetime | None = None
    network: str = "unknown"
    rx_mbps: float | None = None
    tx_mbps: float | None = None


@dataclass(frozen=True)
class WidgetValue:
    label: str
    text: str
    tone: str = "normal"


def readings(snapshot, keys, drive="C:"):
    out = {}
    for key in keys:
        label = WIDGET_LABELS[key]
        if key in ("cpu", "ram"):
            value = getattr(snapshot, key)
            out[key] = WidgetValue(label, "—" if value is None else f"{value}%",
                                   "alert" if value is not None and value >= 90 else "normal")
        elif key == "vpn":
            value, tone = {"адаптер UP": ("Адаптер UP", "success"), "адаптер DOWN": ("Адаптер DOWN", "muted"), "выключен": ("Выкл", "muted")}.get(snapshot.vpn, ("—", "muted"))
            out[key] = WidgetValue(label, value, tone)
        elif key == "network":
            value, tone = {"internet": ("Онлайн", "success"), "local": ("Только LAN", "alert"),
                           "offline": ("Офлайн", "alert"), "limited": ("Ограничен", "alert")}.get(snapshot.network, ("—", "muted"))
            out[key] = WidgetValue(label, value, tone)
        elif key in ("rx", "tx"):
            speed = getattr(snapshot, key+"_mbps")
            out[key] = WidgetValue(label, "—" if speed is None else f"{speed:.1f}", "muted" if speed is None else "normal")
        elif key == "clock":
            out[key] = WidgetValue(label, (snapshot.clock or datetime.now()).strftime("%H:%M"))
        elif key == "disk":
            disk = snapshot.disk
            value = "—" if disk is None else f"{disk.free / (1024**3):.1f} ГиБ"
            tone = "alert" if disk and disk.total > 0 and disk.free / disk.total < .1 else "normal"
            out[key] = WidgetValue("Диск " + drive, value, tone)
    return out

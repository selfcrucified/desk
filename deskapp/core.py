"""Settings, catalog and safe dispatch, independent of Tk and Win32."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import tempfile
import stat
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import urlparse
from typing import Iterable

from .search import norm, rank, search
from .system_actions import ACTIONS, open_action
from .widgets import DEFAULT_WIDGETS, WIDGET_REVISION, validate_widgets, upgrade_widgets, normalize_drive
from .scenarios import Scene, validate_scenes
from .parameters import parameter_names
from .personalization import PanelPrefs, ordered_pins
from .runtime import external_process_environment

HOME = Path.home()
SETTINGS = Path(os.environ.get("LOCALAPPDATA", str(HOME / ".config"))) / "DESK" / "config.json"
KINDS = {"open", "url", "command", "task", "auto", "internal", "system"}
MAX_FILES = 12000
MAX_DIRS = 3000
MAX_SCAN_ENTRIES = 60000
SKIP_DIRS = {"node_modules", "__pycache__", "appdata", "$recycle.bin", "system volume information"}
COMMAND_EXTENSIONS = {".exe", ".bat", ".cmd", ".ps1"}

@dataclass(frozen=True)
class Item:
    id: str
    name: str
    kind: str
    target: str
    detail: str = ""
    aliases: str = ""
    args: tuple[str, ...] = ()
    pinned: bool = False
    prompt_args: bool = False

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("Команда должна быть объектом.")
        required = ("id", "name", "kind", "target")
        if any(not isinstance(raw.get(k), str) or not raw[k].strip() for k in required):
            raise ValueError("Некорректное имя, идентификатор или путь.")
        kind = raw["kind"]
        if kind not in KINDS or kind == "internal":
            raise ValueError("Неизвестный тип команды.")
        args = raw.get("args", [])
        if not isinstance(args, (list, tuple)) or not all(isinstance(a, str) for a in args):
            raise ValueError("Аргументы должны быть списком строк.")
        if kind == "system" and (raw["target"] not in ACTIONS or args):
            raise ValueError("Некорректное системное действие.")
        if kind == "url":
            url = urlparse(raw["target"])
            if url.scheme not in ("http", "https") or not url.netloc:
                raise ValueError("Поддерживаются ссылки HTTP и HTTPS.")
        prompt = raw.get("prompt_args", False)
        if type(prompt) is not bool:
            raise ValueError("Режим параметров должен быть логическим значением.")
        item = cls(raw["id"], raw["name"], kind, raw["target"],
                   str(raw.get("detail", "")), str(raw.get("aliases", "")),
                   tuple(args), bool(raw.get("pinned", False)), prompt)
        parameter_names(item)
        return item

def system_items():
    return [Item("system-"+a.key, a.name, "system", a.key, "Параметры Windows", a.aliases) for a in ACTIONS.values()]

def builtin_web_items():
    return [Item("web-speedtest", "Тест скорости интернета", "url", "https://speed.cloudflare.com/",
                 "Замер по запросу · браузер", "speedtest speed test пинг интернет скорость сети спидтест")]


def scene_items(scenes):
    return [Item(s.id, s.name, "scene", s.id, (f"Пространство · {len(s.layout)} окна" if s.layout else f"Сценарий · {len(s.steps)} действ."), s.aliases, pinned=s.pinned) for s in scenes]

def defaults():
    return [
        Item("flow", "FLOW", "auto", "FLOW", "Система", "флоу", pinned=True),
        Item("notes", "NOTES", "url", "https://selfcrucified.github.io/notes/", "Заметки", "нотес записи", pinned=True),
        Item("lecture", "LECTURE", "auto", "LECTURE", "Лекции", "лекчер видео", pinned=True),
        Item("vpn", "VPN", "auto", "AmneziaWG", "Подключение", "впн запред amnezia", pinned=True),
        Item("tasks", "Процессы", "command", "taskmgr.exe", "Диспетчер задач", "task manager", pinned=True),
        Item("files", "Папки", "open", str(HOME), "Проводник", "папка explorer", pinned=True),
        Item("zapret", "Zapret", "auto", "Zapret", "Сетевой инструмент", "запрет"),
        Item("hmpg", "HMPG", "url", "https://selfcrucified.github.io/hmpg/", "Домашняя страница", "дом стартовая"),
    ]

@dataclass
class Config:
    items: list[Item] = field(default_factory=defaults)
    roots: list[str] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)
    widgets: list[str] = field(default_factory=lambda: list(DEFAULT_WIDGETS))
    disk_drive: str = field(default_factory=lambda: normalize_drive(os.getenv("SystemDrive", "C:")))
    scenes: list[Scene] = field(default_factory=list)
    panel: PanelPrefs = field(default_factory=PanelPrefs)

    @classmethod
    def load(cls, path=SETTINGS):
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise ValueError("Неподдерживаемая версия настроек.")
        items = [Item.from_dict(x) for x in data["items"]]
        if len({x.id for x in items}) != len(items):
            raise ValueError("Повторяющиеся идентификаторы команд.")
        roots = data.get("roots", [])
        recent = data.get("recent", [])
        if not isinstance(roots, list) or not all(isinstance(x, str) for x in roots):
            raise ValueError("Некорректные поисковые папки.")
        if not isinstance(recent, list) or not all(isinstance(x, str) for x in recent):
            raise ValueError("Некорректная история.")
        widgets = upgrade_widgets(data.get("widgets", list(DEFAULT_WIDGETS)), data.get("widget_revision"))
        disk_drive = normalize_drive(data.get("disk_drive", os.getenv("SystemDrive", "C:")))
        scenes = validate_scenes(data.get("scenes", []), {x.id for x in items})
        panel = PanelPrefs.from_dict(data.get("panel", {}))
        return cls(items, roots, recent[:20], widgets, disk_drive, scenes, panel)

    def save(self, path=SETTINGS):
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"schema": 1, "items": [asdict(x) for x in self.items],
                "roots": self.roots, "recent": self.recent[:20],
                "widgets": validate_widgets(self.widgets), "widget_revision": WIDGET_REVISION, "disk_drive": normalize_drive(self.disk_drive),
                "scenes": [asdict(s) for s in validate_scenes([asdict(s) for s in self.scenes], {i.id for i in self.items})],
                "panel": asdict(PanelPrefs.from_dict(asdict(self.panel)))}
        for item in self.items:
            parameter_names(item)
        # Atomic replacement; interrupted saves leave the old config intact.
        fd, name = tempfile.mkstemp(prefix=".desk-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def remember(self, id):
        self.recent = [id] + [x for x in self.recent if x != id]
        self.recent = self.recent[:20]

def favorite_items(config):
    return ordered_pins(scene_items(config.scenes)+config.items,config.panel)


def toggle_pin(config,item):
    """Pin only an existing catalog result. Indexed paths become explicit saved actions."""
    order=[i.id for i in favorite_items(config)]
    if item.kind == "scene":
        current=next((x for x in config.scenes if x.id==item.id),None)
        if current is None:
            return None
        pinned=not current.pinned
        record=replace(current,pinned=pinned)
        config.scenes=([record]+[s for s in config.scenes if s.id!=item.id]) if pinned else [
            record if s.id==item.id else s for s in config.scenes]
    elif item.kind in KINDS and item.kind!="internal":
        current=next((x for x in config.items if x.id==item.id),None)
        pinned=not (current and current.pinned)
        record=Item.from_dict(asdict(replace(current or item,pinned=pinned)))
        config.items=([record]+[i for i in config.items if i.id!=item.id]) if pinned else [
            record if i.id==item.id else i for i in config.items]
    else:
        return None
    order=[i for i in order if i!=item.id]
    config.panel=replace(config.panel,order=tuple(([item.id]+order) if pinned else order))
    return pinned


def new_id():
    return "user-" + uuid.uuid4().hex

def path_id(path):
    return "path:" + os.path.normcase(os.path.abspath(path))

def windows_app_roots():
    values = []
    for env in ("APPDATA", "PROGRAMDATA"):
        if os.getenv(env):
            values.append(Path(os.environ[env]) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    values.append(HOME / "Desktop")
    if os.getenv("PUBLIC"):
        values.append(Path(os.environ["PUBLIC"]) / "Desktop")
    return values

def is_reparse(path):
    try:
        info = os.lstat(path)
        return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)
    except OSError:
        return True

def local_index_root(root):
    """Reject UNC/device/mapped-network paths before probing the filesystem."""
    if os.name == "nt":
        if not root.is_absolute() or len(root.drive) != 2 or root.drive[1] != ":":
            return False
        if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) not in (2, 3, 5, 6):
            return False
    # A selected root can itself be below a junction/symlink.
    return not any(is_reparse(path) for path in (*reversed(root.parents), root)) and root.is_dir()


def walk_index(roots: Iterable[str | Path], apps=False, stop=None):
    """Bounded local enumeration even in a directory with millions of entries."""
    out, seen, visited, scanned = [], set(), set(), 0
    for raw in roots:
        if (stop and stop.is_set()) or len(visited) >= MAX_DIRS or scanned >= MAX_SCAN_ENTRIES:
            break
        root = Path(os.path.expandvars(str(raw))).expanduser()
        if not local_index_root(root):
            continue
        pending = [root]
        while pending:
            if (stop and stop.is_set()) or len(visited) >= MAX_DIRS or len(out) >= MAX_FILES or scanned >= MAX_SCAN_ENTRIES:
                return out
            parent = pending.pop()
            ident = path_id(str(parent))
            if ident in visited or is_reparse(parent):
                continue
            visited.add(ident)
            entries = []
            children = []
            try:
                with os.scandir(parent) as listing:
                    for entry in listing:
                        if stop and stop.is_set():
                            return out
                        if scanned >= MAX_SCAN_ENTRIES:
                            break
                        scanned += 1
                        if entry.name.startswith("."):
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                            attrs = getattr(info, "st_file_attributes", 0)
                            if stat.S_ISLNK(info.st_mode) or attrs & 0x402:  # reparse or hidden
                                continue
                            directory = stat.S_ISDIR(info.st_mode)
                        except OSError:
                            continue
                        if directory and entry.name.casefold() in SKIP_DIRS:
                            continue
                        path = Path(entry.path)
                        if directory:
                            children.append(path)
                        if not apps or (not directory and path.suffix.casefold() in (".lnk", ".url")):
                            if path_id(str(path)) not in seen:
                                entries.append((entry.name, path, directory))
                        # No need to buffer more candidates than the output limit.
                        if len(entries) >= MAX_FILES - len(out):
                            break
            except OSError:
                pass
            for name, path, directory in sorted(entries, key=lambda x: x[0]):
                if (stop and stop.is_set()) or len(out) >= MAX_FILES:
                    return out
                ident = path_id(str(path))
                if ident not in seen:
                    seen.add(ident)
                    out.append(Item(ident, path.stem if apps else path.name, "open", str(path),
                                    "Приложение" if apps else ("Папка" if directory else "Файл")))
            pending.extend(sorted(children, reverse=True))
    return out


def auto_target(item, apps):
    target = norm(item.target)
    candidates = [x for x in apps if norm(x.name) == target or norm(x.name).startswith(target + " ")]
    return sorted(candidates, key=lambda x: (norm(x.name) != target, len(x.name)))[0] if candidates else None

def command_extension(target, args=()):
    suffix = Path(target).suffix.casefold()
    if suffix not in COMMAND_EXTENSIONS:
        raise ValueError("Команда должна быть EXE, BAT, CMD или PS1.")
    if suffix in (".bat", ".cmd") and args:
        raise ValueError("Для BAT/CMD с аргументами используйте отдельный ярлык или скрипт-обёртку.")
    return suffix


def resolve_executable(target):
    """Use an explicit full EXE path; never let CreateProcess search the current directory."""
    if os.name != "nt":
        return target  # dispatch is Windows-only in the UI
    candidate = Path(target)
    if candidate.is_absolute():
        if candidate.is_file():
            return str(candidate)
        raise FileNotFoundError(target)
    if candidate.name != target or candidate.drive:
        raise ValueError("Укажи абсолютный путь к EXE или только имя файла.")
    # System32 first, followed by absolute PATH directories, not the current directory.
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    dirs = [windows / "System32", windows]
    dirs.extend(Path(p.strip('"')) for p in os.environ.get("PATH", "").split(os.pathsep) if p)
    cwd = Path.cwd()
    for folder in dirs:
        if folder.is_absolute() and os.path.normcase(os.path.abspath(folder)) != os.path.normcase(str(cwd)):
            path = folder / candidate
            if path.is_file():
                return str(path)
    raise FileNotFoundError(target)


def system_executable(relative):
    """Fixed Windows system tools must not be resolved via user PATH."""
    if os.name != "nt":
        return Path(relative).name
    path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / relative
    return resolve_executable(str(path))



def dispatch(item):
    """Only execute an explicit configured command or selected indexed path. No shell search."""
    with external_process_environment():
        _dispatch(item)


def _dispatch(item):
    if item.prompt_args:
        raise ValueError("Сначала заполни параметры команды.")
    if item.kind == "auto":
        raise ValueError("Сначала укажите путь к приложению.")
    if item.kind == "system":
        if item.args:
            raise ValueError("Системное действие не принимает аргументы.")
        open_action(item.target)
        return
    target = os.path.expandvars(os.path.expanduser(item.target))
    if item.kind == "url":
        parsed = urlparse(target)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Недопустимый URL.")
        os.startfile(target)
    elif item.kind == "open":
        if not os.path.exists(target):
            raise FileNotFoundError(target)
        os.startfile(target)
    elif item.kind == "task":
        # Reuse an existing task, without modifying or creating any services/tasks.
        result = subprocess.run([system_executable("schtasks.exe"), "/Run", "/TN", target],
                                capture_output=True, timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError("Планировщик не смог запустить задачу. Проверьте её имя и разрешения.")
    elif item.kind == "command":
        suffix = command_extension(target, item.args)
        if suffix in (".bat", ".cmd"):
            if not os.path.isfile(target):
                raise FileNotFoundError(target)
            os.startfile(os.path.abspath(target))
        elif suffix == ".ps1":
            if not os.path.isfile(target):
                raise FileNotFoundError(target)
            subprocess.Popen([system_executable("WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile", "-File", os.path.abspath(target), *item.args], shell=False)
        else:
            executable = resolve_executable(target)
            subprocess.Popen([executable, *item.args], shell=False,
                             cwd=os.path.dirname(executable) if os.path.isabs(executable) else None)
    else:
        raise ValueError("Недопустимый тип команды.")

"""Settings, catalog and safe dispatch, independent of Tk and Win32."""
from __future__ import annotations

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

HOME = Path.home()
SETTINGS = Path(os.environ.get("LOCALAPPDATA", str(HOME / ".config"))) / "DESK" / "config.json"
KINDS = {"open", "url", "command", "task", "auto", "internal", "system"}
MAX_FILES = 12000
MAX_DIRS = 3000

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
        Item("notes", "NOTES", "auto", "NOTES", "Заметки", "нотес записи", pinned=True),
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

def walk_index(roots: Iterable[str | Path], apps=False, stop=None):
    """Bounded, local-only indexing; no content reading or directory symlink traversal."""
    out, seen, visited = [], set(), 0
    for raw in roots:
        root = Path(os.path.expandvars(str(raw))).expanduser()
        if not root.is_dir() or is_reparse(root):
            continue
        if os.name == "nt" and str(root).startswith("\\\\"):
            continue
        for parent, dirs, names in os.walk(root, followlinks=False):
            visited += 1
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                             d.casefold() not in {"node_modules", "__pycache__", "appdata", "$recycle.bin", "system volume information"}
                             and not is_reparse(os.path.join(parent, d)))
            if (stop and stop.is_set()) or visited > MAX_DIRS or len(out) >= MAX_FILES:
                return out
            entries = names if apps else dirs + names
            for name in sorted(entries):
                if (stop and stop.is_set()) or len(out) >= MAX_FILES:
                    return out
                if name.startswith("."):
                    continue
                path = Path(parent) / name
                if is_reparse(path):
                    continue
                if apps and path.suffix.casefold() not in (".lnk", ".url"):
                    continue
                id = path_id(str(path))
                if id in seen:
                    continue
                seen.add(id)
                out.append(Item(id, path.stem if apps else path.name, "open", str(path),
                                "Приложение" if apps else ("Папка" if name in dirs else "Файл")))
    return out

def auto_target(item, apps):
    target = norm(item.target)
    candidates = [x for x in apps if norm(x.name) == target or norm(x.name).startswith(target + " ")]
    return sorted(candidates, key=lambda x: (norm(x.name) != target, len(x.name)))[0] if candidates else None

def dispatch(item):
    """Only execute an explicit configured command or selected indexed path. No shell search."""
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
        result = subprocess.run(["schtasks.exe", "/Run", "/TN", target],
                                capture_output=True, timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError("Планировщик не смог запустить задачу. Проверьте её имя и разрешения.")
    elif item.kind == "command":
        if target.lower().endswith((".bat", ".cmd")):
            if item.args:
                raise ValueError("Для BAT/CMD с аргументами используйте отдельный ярлык или скрипт-обёртку.")
            if not os.path.isfile(target):
                raise FileNotFoundError(target)
            os.startfile(target)
        elif target.lower().endswith(".ps1"):
            if not os.path.isfile(target):
                raise FileNotFoundError(target)
            subprocess.Popen(["powershell.exe", "-NoProfile", "-File", target, *item.args])
        else:
            subprocess.Popen([target, *item.args], shell=False,
                             cwd=os.path.dirname(target) if os.path.isabs(target) else None)
    else:
        raise ValueError("Недопустимый тип команды.")

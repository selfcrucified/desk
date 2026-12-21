"""Explicit multi-launch scenarios; no scheduler, shell expansion or nested scenarios."""
from __future__ import annotations

from dataclasses import dataclass, replace
import threading
import uuid
from .workspaces import WindowRule, validate_rules, select_reused, wait_for_windows
from .windowing import build_layout, apply_layout

MAX_SCENES = 30
MAX_STEPS = 12
ALLOWED_KINDS = frozenset({"open", "url", "command", "task", "system"})


@dataclass(frozen=True)
class Scene:
    id: str
    name: str
    steps: tuple[str, ...]
    aliases: str = ""
    delay_ms: int = 500
    pinned: bool = False
    layout: tuple[WindowRule, ...] = ()

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("Сценарий должен быть объектом.")
        ident, name, steps = raw.get("id"), raw.get("name"), raw.get("steps")
        if not isinstance(ident, str) or not ident.startswith("scene-") or len(ident) > 80:
            raise ValueError("Некорректный идентификатор сценария.")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError("Укажите название сценария (до 80 символов).")
        if (not isinstance(steps, (list, tuple)) or not 1 <= len(steps) <= MAX_STEPS or
                not all(isinstance(s, str) and s.strip() and not s.startswith("scene-") for s in steps) or
                len(set(steps)) != len(steps)):
            raise ValueError(f"Выберите от 1 до {MAX_STEPS} разных действий; вложенные сценарии не поддерживаются.")
        delay = raw.get("delay_ms", 500)
        if type(delay) is not int or not 0 <= delay <= 5000:
            raise ValueError("Пауза должна быть от 0 до 5000 мс.")
        aliases = raw.get("aliases", "")
        if not isinstance(aliases, str) or len(aliases) > 300:
            raise ValueError("Ключевые слова должны быть строкой до 300 символов.")
        layout = validate_rules(raw.get("layout", []), steps)
        return cls(ident, name.strip(), tuple(steps), aliases.strip(), delay, bool(raw.get("pinned", False)), layout)


def new_scene_id():
    return "scene-" + uuid.uuid4().hex


def validate_scenes(raw, occupied=()):
    if not isinstance(raw, list) or len(raw) > MAX_SCENES:
        raise ValueError(f"Допустимо не более {MAX_SCENES} сценариев.")
    scenes = [Scene.from_dict(s) for s in raw]
    ids = {s.id for s in scenes}
    if len(ids) != len(scenes) or ids.intersection(occupied):
        raise ValueError("Повторяющийся идентификатор сценария.")
    return scenes


@dataclass(frozen=True)
class PlanStep:
    name: str
    target: object
    step_id: str = ""


@dataclass(frozen=True)
class SceneResult:
    completed: int
    total: int
    cancelled: bool = False
    failed_name: str = ""
    error: str = ""
    reused: int = 0
    placed: int = 0
    layout_total: int = 0

    @property
    def success(self):
        return not self.cancelled and not self.error and self.completed == self.total and self.placed == self.layout_total


def build_plan(scene, configured, apps, auto_resolver):
    """Resolve every reference first; nothing runs if an action is absent or invalid."""
    by_id = {i.id: i for i in configured}
    steps = []
    problems = []
    for ident in scene.steps:
        item = by_id.get(ident)
        if item is None:
            problems.append(f"Не найдено действие: {ident}")
            continue
        resolved = auto_resolver(item, apps) if item.kind == "auto" else item
        if resolved is None:
            problems.append(f"Не настроено приложение: {item.name}")
        elif resolved.kind not in ALLOWED_KINDS:
            problems.append(f"Недопустимое действие: {item.name}")
        else:
            steps.append(PlanStep(item.name, resolved, ident))
    if problems:
        raise ValueError("\n".join(problems))
    if not steps:
        raise ValueError("Сценарий пуст.")
    return tuple(steps)


def resolve_plan_parameters(plan, collect):
    """Collect all values before launch; cancellation invalidates the entire plan."""
    result = []
    for step in plan:
        resolved = collect(step.target)
        if resolved is None:
            return None
        if resolved.prompt_args:
            raise ValueError("Не заполнены параметры: " + step.name)
        result.append(PlanStep(step.name, resolved, step.step_id))
    return tuple(result)


def plan_preview(plan, delay_ms):
    """Exact per-step targets and arguments, shown before every execution."""
    lines = []
    for i, step in enumerate(plan, 1):
        target = step.target
        line = f"{i}. {step.name}\n   {target.kind}: {target.target}"
        if target.args:
            line += "\n   Аргументы: " + repr(list(target.args))
        lines.append(line)
    lines.append(f"Пауза: {delay_ms/1000:g} с. Открытые приложения не будут закрыты при отмене.")
    return "\n\n".join(lines)


def run_plan(plan, dispatch, delay_ms=500, cancel=None, progress=None, reuse_ids=()):
    """Sequential submissions; stop on first failure or cancellation between launches."""
    cancel = cancel if cancel is not None else threading.Event()
    count, total, reused = 0, len(plan), 0
    for step in plan:
        if cancel.is_set():
            return SceneResult(count, total, cancelled=True, reused=reused)
        reused_step = step.step_id in reuse_ids
        try:
            if reused_step:
                reused += 1
            else:
                dispatch(step.target)
        except Exception as exc:
            return SceneResult(count, total, failed_name=step.name, error=str(exc) or type(exc).__name__, reused=reused)
        count += 1
        if progress:
            progress(count, total, step.name + (" · уже открыто" if reused_step else ""))
        if count < total and cancel.wait(delay_ms/1000):
            return SceneResult(count, total, cancelled=True, reused=reused)
    return SceneResult(count, total, reused=reused)


def run_workspace(scene, plan, dispatch, scan, monitor, inspect, move, cancel=None, progress=None, phase=None, **wait_options):
    """Run configured actions; only then place an entirely resolved set of distinct windows."""
    cancel = cancel if cancel is not None else threading.Event()
    total = len(scene.layout)
    if not total:
        return run_plan(plan,dispatch,scene.delay_ms,cancel,progress)
    if cancel.is_set():
        return SceneResult(0,len(plan),cancelled=True,layout_total=total)
    try:
        reused = select_reused(scene.layout,scan()) if any(r.reuse for r in scene.layout) else {}
    except Exception as exc:
        return SceneResult(0,len(plan),failed_name="Рабочее пространство",error=str(exc),layout_total=total)
    result = run_plan(plan,dispatch,scene.delay_ms,cancel,progress,reuse_ids=reused)
    result = replace(result,layout_total=total)
    if result.cancelled or result.error:
        return result
    if phase:
        phase("Ожидаю окна для раскладки…")
    try:
        windows,error = wait_for_windows(scene.layout,scan,cancel,reused=reused,**wait_options)
        if cancel.is_set():
            return replace(result,cancelled=True)
        if windows is None:
            return replace(result,failed_name="Раскладка",error=error or "Окна не найдены.")
        placement = build_layout(windows,monitor(windows[0]))
        by_handle = {w.hwnd:rule for w,rule in zip(windows,scene.layout)}
        def checked_inspect(hwnd):
            candidate=inspect(hwnd)
            return candidate if candidate is not None and by_handle[hwnd].matches(candidate) else None
        if phase:
            phase("Размещаю окна…")
        placed=apply_layout(placement,checked_inspect,move,cancel)
        return replace(result,placed=placed.requested,cancelled=placed.cancelled,
                       failed_name="Раскладка" if placed.error else "",error=placed.error)
    except Exception as exc:
        return replace(result,failed_name="Раскладка",error=str(exc) or type(exc).__name__)

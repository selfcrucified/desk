"""Allowlisted Windows Settings pages. No shell, no elevation, no setting mutations."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class SystemAction:
    key: str
    name: str
    uri: str
    aliases: str


ACTIONS = {a.key: a for a in (
    SystemAction("display", "Экран", "ms-settings:display", "монитор разрешение масштаб яркость display monitor"),
    SystemAction("sound", "Звук", "ms-settings:sound", "аудио микрофон динамики громкость sound audio"),
    SystemAction("network", "Сеть", "ms-settings:network-status", "интернет ethernet wifi вайфай network"),
    SystemAction("vpn", "VPN Windows", "ms-settings:network-vpn", "впн сеть vpn windows"),
    SystemAction("bluetooth", "Bluetooth", "ms-settings:bluetooth", "блютуз устройства наушники"),
    SystemAction("storage", "Хранилище", "ms-settings:storagesense", "диск память место storage disk"),
    SystemAction("apps", "Приложения Windows", "ms-settings:appsfeatures", "удаление установленные программы apps software"),
    SystemAction("update", "Обновления Windows", "ms-settings:windowsupdate", "виндовс windows update обновление"),
    SystemAction("power", "Питание", "ms-settings:powersleep", "сон энергия экран power sleep"),
    SystemAction("personalization", "Персонализация", "ms-settings:personalization", "темы обои цвет appearance wallpaper"),
    SystemAction("about", "О системе", "ms-settings:about", "характеристики компьютер версия windows system about"),
    SystemAction("privacy", "Конфиденциальность", "ms-settings:privacy", "разрешения privacy permissions"),
)}


def open_action(key):
    action = ACTIONS.get(key)
    if action is None:
        raise ValueError("Неизвестное системное действие.")
    # Only a predefined Settings URI can reach ShellExecute via startfile.
    if os.name != "nt":
        raise OSError("Системные действия доступны только в Windows.")
    os.startfile(action.uri)

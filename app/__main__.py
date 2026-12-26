"""Entry point: ``python -m app`` (or run.bat)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deadlock-teammates",
        description="Deadlock Teammates — отдельное окно со знакомыми игроками из текущего матча.",
    )
    parser.add_argument("--demo", action="store_true", help="показать окно с демо-данными (без датчика и сети)")
    parser.add_argument("--port", type=int, default=None, help="порт локального HTTP-моста (по умолчанию 27341)")
    parser.add_argument("--https-port", type=int, default=None, help="порт локального HTTPS-моста для датчика (по умолчанию 27342)")
    parser.add_argument("--no-server", action="store_true", help="не запускать локальный мост")
    parser.add_argument("--screenshot", metavar="PATH", help=argparse.SUPPRESS)
    parser.add_argument("--install-sensor", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--install-result", metavar="PATH", help=argparse.SUPPRESS)
    parser.add_argument("--deadlock-dir", metavar="PATH", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.install_sensor:
        from .sensor_install import install_sensor

        result = install_sensor(deadlock_dir=args.deadlock_dir)
        if args.install_result:
            try:
                Path(args.install_result).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        elif sys.stdout is not None:
            print(result.get("message") or "")
        return 0 if result.get("ok") else 1

    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print("PySide6 не установлен. Выполните: python -m pip install -r requirements.txt")
        return 1

    from . import config
    from .notes import NotesStore

    if args.port:
        config.BRIDGE_PORT = int(args.port)
    if args.https_port:
        config.BRIDGE_HTTPS_PORT = int(args.https_port)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(config.APP_NAME)

    from .ui import theme
    from .ui.main_window import MainWindow

    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(theme.QSS)

    server = None
    https_server = None
    demo = bool(args.demo)
    notes = None if demo else NotesStore(config.data_dir() / "notes.json")
    if demo:
        from .demo import build_demo_core

        core = build_demo_core()
    else:
        from .api import DeadlockAPI
        from .cache import JsonCache
        from .core import Core
        from .history import HistoryService
        from .server import BridgeServer
        from .teamstats import TeamStatsService

        cache = JsonCache(config.data_dir() / "cache.json")
        api = DeadlockAPI(cache)
        service = HistoryService(api, cache)
        core = Core(service, team_service=TeamStatsService(api, cache))
        if not args.no_server:
            try:
                server = BridgeServer(core, host=config.BRIDGE_HOST, port=config.BRIDGE_PORT)
                server.start()
            except OSError as exc:
                QMessageBox.critical(
                    None,
                    config.APP_NAME,
                    f"Не удалось запустить локальный мост на {config.BRIDGE_HOST}:{config.BRIDGE_PORT}.\n\n"
                    f"{exc}\n\n"
                    "Возможно, приложение уже запущено или порт занят другой программой.\n"
                    "Закройте лишний экземпляр или укажите другой порт: python -m app --port <порт> "
                    "(и пересоберите датчик с тем же портом).",
                )
                return 1

            # The game's HTML panel only loads https:// URLs, so the sensor uses
            # a local HTTPS listener on a separate port (same core / bridge page).
            try:
                from . import certs
                from .server import BridgeServer as _BridgeServer

                cert_paths = certs.ensure_certs()
                certs.install_ca_windows(cert_paths["ca_cer"], cert_paths["ca_cert"])
                https_server = _BridgeServer(
                    core,
                    host=config.BRIDGE_HOST,
                    port=config.BRIDGE_HTTPS_PORT,
                    ssl_context=certs.ssl_context(cert_paths),
                )
                https_server.start()
            except Exception as exc:  # noqa: BLE001 - show a clear message; HTTP bridge still runs
                https_server = None
                QMessageBox.warning(
                    None,
                    config.APP_NAME,
                    f"Не удалось запустить HTTPS-мост для датчика на {config.BRIDGE_HOST}:{config.BRIDGE_HTTPS_PORT}.\n\n"
                    f"{exc}\n\n"
                    "Датчик в игре не сможет связаться с приложением. Проверьте, что порт свободен, "
                    "и перезапустите приложение.",
                )

    window = MainWindow(core, server=https_server or server, demo=demo, notes=notes)
    if server is not None:
        app.aboutToQuit.connect(server.stop)
    if https_server is not None:
        app.aboutToQuit.connect(https_server.stop)
    window.show()

    if args.screenshot:
        def shoot() -> None:
            try:
                window.grab().save(args.screenshot)
            finally:
                window.close()
                app.quit()

        QTimer.singleShot(1500, shoot)

    code = app.exec()
    if https_server is not None:
        https_server.stop()
    if server is not None:
        server.stop()
    return int(code)


if __name__ == "__main__":
    sys.exit(main())

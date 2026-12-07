"""Application entry for the QML user interface (what ``main.py`` starts)."""
import logging
import os
import sys
from typing import List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
logger = logging.getLogger("apex_vision.qml_app")


def run(argv: Optional[List[str]] = None) -> int:
    """Start the QML application. ``argv[1]`` may be a solution file to open directly."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QGuiApplication
    from PyQt6.QtQml import QQmlApplicationEngine

    # The interface customises its own controls, but a few Qt Quick Controls items are used
    # as-is (ScrollBar, ToolTip).  Under the platform's native style those cannot be
    # recoloured and draw near-black scrollbars against the light panels, so pin the
    # stylable Basic style.  Qt reads this at start-up, before any QML is loaded (the
    # PyQt6 QtQuickControls2 binding is not installed, so it cannot be set from Python).
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

    from apex_vision.core.logging_setup import install_global_excepthook, setup_logging
    from apex_vision.qml_backend import AppBackend, FrameProvider
    from apex_vision.qml_services import install_services
    from apex_vision.sdk.manager import PluginManager

    argv = list(sys.argv if argv is None else argv)
    setup_logging()
    install_global_excepthook()
    try:
        PluginManager.get_instance().discover_and_load_all()
    except Exception as exc:
        logger.warning("Failed to discover plugins during QML startup: %s", exc)

    app = QGuiApplication(argv)
    app.setApplicationName("Apex Industrial Vision Studio")
    app.setOrganizationName("ApexVision")
    from apex_vision.app_icon import install as install_icon
    install_icon(app)

    engine = QQmlApplicationEngine()
    provider = FrameProvider()
    engine.addImageProvider("frame", provider)
    engine._provider = provider                      # keep a Python reference for set_array()
    backend = AppBackend(provider)
    engine.rootContext().setContextProperty("appBackend", backend)
    engine._services = install_services(engine, backend)   # lens, camera, plugins, inspection
    engine.addImportPath(os.path.join(ROOT, "qml"))
    engine.load(QUrl.fromLocalFile(os.path.join(ROOT, "qml", "Main.qml")))
    if not engine.rootObjects():
        logger.error("The QML interface failed to load")
        return 1

    def release_hardware():
        try:
            backend.stopAll()
            backend.engine.stop()
        except Exception as exc:
            logger.warning("Error stopping flows during exit: %s", exc)
        try:
            from apex_vision.core import comm_manager
            comm_manager.get_manager().stop_all()
        except Exception as exc:
            logger.warning("Error stopping comm devices during exit: %s", exc)
        try:
            engine._services["appCamera"].shutdown()
            from apex_vision.core.camera_manager import CameraManager
            if CameraManager._instance is not None:
                CameraManager._instance.close_all()
        except Exception as exc:                     # never block the exit
            logger.warning("Error releasing cameras during exit: %s", exc)

    app.aboutToQuit.connect(release_hardware)
    backend.closeApproved.connect(app.quit)

    quit_after = os.environ.get("APEX_AUTOQUIT_MS")        # test hook: leave the event loop after N ms
    if quit_after and quit_after.isdigit():
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(int(quit_after), app.quit)

    target = next((a for a in argv[1:] if os.path.isfile(a)), None)
    backend.startup(os.path.abspath(target) if target else None)
    return app.exec()

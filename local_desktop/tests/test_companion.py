import ctypes
import sys
import time
import wave

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from src.companion import Collie, CompanionController, write_click
from src.daily_wrap import daily_summary
from src.input_feedback import WindowsInputListener
from src.models import DailyLog, Project, Task, Workspace
from test_regressions import window_for_workspace


def qapp():
    return QApplication.instance() or QApplication([])


def test_generated_sounds_are_short_distinct_pcm(tmp_path):
    contents = []
    for kind in ('mouse', 'keyboard'):
        path = tmp_path / f'{kind}.wav'
        write_click(path, kind)
        with wave.open(str(path)) as stream:
            assert stream.getnchannels() == 1
            assert stream.getsampwidth() == 2
            assert 0.015 < stream.getnframes() / stream.getframerate() < 0.06
            contents.append(stream.readframes(stream.getnframes()))
    assert contents[0] != contents[1]
    assert any(contents[0]) and any(contents[1])


def test_default_mute_filtering_and_restart_opt_in(tmp_path):
    qapp()
    parent = QWidget()
    settings = QSettings(str(tmp_path / 'settings.ini'), QSettings.IniFormat)
    controller = CompanionController(parent, settings)
    try:
        assert not controller.enabled and not controller.global_enabled
        controller._option('keyboard', False)
        controller.input('keyboard')
        assert controller.dog.state == 'idle'
        controller.input('mouse')
        assert controller.dog.state == 'mouse'
        assert controller.effects == {}  # Muted operation never initializes audio.
        controller.shutdown()
        settings.setValue('global', True)
        restarted = CompanionController(parent, settings)
        assert not restarted.global_enabled and restarted.listener is None
        restarted.shutdown()
    finally:
        controller.shutdown()
        parent.close()


def test_close_ignores_queued_global_events(tmp_path):
    qapp()
    parent = QWidget()
    controller = CompanionController(parent, QSettings(str(tmp_path / 'settings.ini'), QSettings.IniFormat))
    controller.global_enabled = True
    controller.shutdown()
    controller._global_input('keyboard')
    assert controller.dog.state == 'idle'
    parent.close()


def test_animation_disabled_and_click_interaction():
    qapp()
    dog = Collie()
    dog.show()
    QTest.mouseClick(dog, __import__('PySide6.QtCore', fromlist=['Qt']).Qt.LeftButton)
    assert dog.state == 'greet'
    dog.animations = False
    before = dog.until
    dog.react('complete')
    assert dog.until == before
    dog.close()


def test_completion_waits_for_save_and_does_not_repeat(monkeypatch):
    workspace = Workspace(projects=[Project(id='p', tasks=[Task(id='t', status='Ongoing')])])
    window = window_for_workspace(monkeypatch, workspace)
    task = workspace.projects[0].tasks[0]
    task.status = 'Closed'
    import src.app as ui
    monkeypatch.setattr(ui, 'save_workspace', lambda _: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError): window.persist()
    assert window.companion.dog.state != 'complete'
    monkeypatch.setattr(ui, 'save_workspace', lambda _: None)
    window.persist()
    assert window.companion.dog.state == 'complete'
    window.companion.dog.state = 'idle'
    window.persist()
    assert window.companion.dog.state == 'idle'
    window.close()


def test_daily_summary_uses_date_and_completed_status():
    done = Task(status='Closed', completedDate='2026-12-11')
    reopened = Task(status='Ongoing', completedDate='2026-12-11')
    p = Project(tasks=[done, reopened], dailyLogs=[DailyLog(date='2026-12-11'), DailyLog(date='2026-12-10')])
    logs, tasks = daily_summary(Workspace(projects=[p]), '2026-12-11')
    assert len(logs) == 1 and tasks == [(p, done)]


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires Windows low-level input hooks')
def test_windows_hooks_receive_other_process_input_and_stop():
    """Separate process sends F24 and a mouse press on the disposable CI desktop."""
    import subprocess
    qapp()
    listener = WindowsInputListener()
    ready, errors, received = [], [], []
    listener.ready.connect(lambda: ready.append(True))
    listener.failed.connect(errors.append)
    listener.activity.connect(received.append)
    def wait_until(predicate, seconds=5):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(20)
        return predicate()
    try:
        listener.start()
        assert wait_until(lambda: ready or errors), 'Listener did not initialize'
        assert not errors, errors
        script = ('import ctypes; u=ctypes.windll.user32; '
                  'u.keybd_event(0x87,0,0,0); u.keybd_event(0x87,0,2,0); '
                  'u.mouse_event(2,0,0,0,0); u.mouse_event(4,0,0,0,0)')
        subprocess.run([sys.executable, '-c', script], check=True)
        assert wait_until(lambda: 'keyboard' in received and 'mouse' in received), received
        assert set(received) <= {'keyboard', 'mouse'}
    finally:
        listener.stop()
        assert listener.wait(5000), 'Hook thread failed to stop'
    QApplication.processEvents()
    count = len(received)
    subprocess.run([sys.executable, '-c', script], check=True)
    QTest.qWait(100); QApplication.processEvents()
    assert len(received) == count


def test_desktop_pet_survives_workspace_minimize_and_can_dock(tmp_path):
    from PySide6.QtCore import Qt
    qapp()
    workspace = QWidget()
    workspace.show()
    controller = CompanionController(workspace, QSettings(str(tmp_path / 'float.ini'), QSettings.IniFormat))
    try:
        controller._option('floating', True)
        pet = controller.pet_window
        QApplication.processEvents()
        assert pet.parentWidget() is None
        assert pet.isVisible() and not controller.dog.isVisible()
        assert pet.windowFlags() & Qt.WindowStaysOnTopHint
        assert pet.testAttribute(Qt.WA_ShowWithoutActivating)
        workspace.showMinimized()
        QApplication.processEvents()
        assert pet.isVisible()
        from PySide6.QtCore import QPointF, QEvent
        from PySide6.QtGui import QMouseEvent
        start = pet.pos()
        anchor = pet.dog.mapToGlobal(pet.dog.rect().center())
        for kind, point in [(QEvent.MouseButtonPress, anchor),
                            (QEvent.MouseMove, anchor + __import__('PySide6.QtCore', fromlist=['QPoint']).QPoint(-30, -25)),
                            (QEvent.MouseButtonRelease, anchor + __import__('PySide6.QtCore', fromlist=['QPoint']).QPoint(-30, -25))]:
            event = QMouseEvent(kind, QPointF(50, 40), QPointF(point), Qt.LeftButton,
                                Qt.LeftButton if kind != QEvent.MouseButtonRelease else Qt.NoButton,
                                Qt.NoModifier)
            QApplication.sendEvent(pet.dog, event)
        assert pet.pos() != start
        assert controller.settings.value('pet_x', type=int) == pet.x()
        controller.react('complete')
        assert pet.dog.state == 'complete'
        controller._option('visible', False)
        assert not pet.isVisible()
        controller._option('visible', True)
        assert pet.isVisible()
        workspace.showNormal()
        controller._option('floating', False)
        assert not pet.isVisible() and controller.dog.isVisible()
    finally:
        controller.shutdown()
        workspace.close()


@pytest.mark.skipif(sys.platform != 'win32', reason='Requires a native Windows desktop')
def test_windows_native_pet_remains_visible_when_workspace_minimized(tmp_path):
    # The suite uses Qt offscreen widgets, whose winId is not an HWND.
    # Verify actual desktop visibility in a fresh process using the Windows QPA.
    import os
    import subprocess
    script = """
import ctypes
from ctypes import wintypes
import sys
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from src.companion import CompanionController
app = QApplication([])
workspace = QWidget()
workspace.resize(700, 500)
workspace.show()
controller = CompanionController(workspace, QSettings(sys.argv[1], QSettings.IniFormat))
visible = ctypes.windll.user32.IsWindowVisible
visible.argtypes = [wintypes.HWND]
try:
    controller._option('floating', True)
    QTest.qWait(100)
    app.processEvents()
    pet = controller.pet_window
    assert visible(int(pet.winId())), 'Native pet was not shown'
    workspace.showMinimized()
    QTest.qWait(100)
    app.processEvents()
    assert visible(int(pet.winId())), 'Workspace minimization hid the pet'
    controller._option('visible', False)
    assert not visible(int(pet.winId())), 'Hide did not hide the native pet'
finally:
    controller.shutdown()
    workspace.close()
"""
    environment = dict(os.environ, QT_QPA_PLATFORM='windows')
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path / 'native.ini')],
                            env=environment, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr

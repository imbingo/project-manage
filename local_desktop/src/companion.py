"""Animated collie and optional synthetic input sounds, independent of workspace data."""
from __future__ import annotations

import math
from pathlib import Path
import random
import struct
import sys
import tempfile
import time
import wave

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel,
                             QPushButton, QMenu, QSlider, QVBoxLayout, QWidget)
from .input_feedback import WindowsInputListener


def write_click(path: Path, kind: str):
    """Deterministic local PCM percussion. No downloaded samples or dog sounds."""
    rng = random.Random(14 if kind == "keyboard" else 27)
    rate, duration = 22050, (0.045 if kind == "keyboard" else 0.025)
    frames = bytearray()
    for index in range(int(rate * duration)):
        t = index / rate
        decay = math.exp(-t * (110 if kind == "keyboard" else 180))
        tone = math.sin(2 * math.pi * (950 if kind == "keyboard" else 1900) * t)
        value = (rng.uniform(-1, 1) * 0.65 + tone * 0.35) * decay * 18000
        frames.extend(struct.pack('<h', int(value)))
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(frames)


class Collie(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("点击和边牧打个招呼；右侧设置可开启全局鼠标 / 键盘声")
        base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
        self.sprites = QPixmap(str(base / 'assets' / 'collie-sprites.png'))
        self.state = 'idle'
        self.until = 0.0
        self.started = time.monotonic()
        self.animations = True
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(50)

    def react(self, state):
        if not self.animations:
            return
        if state in ('mouse', 'keyboard') and self.state in ('complete', 'saved', 'greet') and time.monotonic() < self.until:
            return
        self.state = state
        self.until = time.monotonic() + (1.3 if state in ('complete', 'greet') else 0.35)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.react('greet')
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = time.monotonic() - self.started if self.animations else 0
        state = self.state if time.monotonic() < self.until else 'idle'
        active = state != 'idle'
        if not self.sprites.isNull():
            frame = {'idle': 0, 'saved': 1, 'complete': 2, 'greet': 3}.get(state, 0)
            if state in ('keyboard', 'mouse'):
                frame = 1 if int(t * 12) % 2 else 0
            cell_w, cell_h = self.sprites.width() / 2, self.sprites.height() / 2
            source = QRectF((frame % 2) * cell_w, (frame // 2) * cell_h, cell_w, cell_h)
            bounce = math.sin(t * 16) * 1.5 if active else math.sin(t * 1.6) * 0.4
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.translate(self.width() / 2, 85 + bounce)
            if state == 'greet':
                p.rotate(math.sin(t * 5) * 3)
            p.drawPixmap(QRectF(-53, -91, 106, 106), self.sprites, source)
            if state == 'idle' and self.animations and t % 5 > 4.85:
                p.setPen(QPen(QColor('#343235'), 2.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(-20, -25), QPointF(-15, -25))
                p.drawLine(QPointF(8, -25), QPointF(13, -25))
            return
        p.translate((self.width() - 160) / 2, 0)
        lift = 9 if state == 'complete' else (3 if state == 'saved' else 0)
        bob = math.sin(t * 25) * 2 if state in ('keyboard', 'mouse') else 0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#e4eaf0'))
        p.drawEllipse(QRectF(25, 78, 113, 8))
        p.setPen(QPen(QColor('#354253'), 1.5))
        p.setBrush(QColor('#303944'))
        # Tail with white tip, wagging only on feedback.
        wag = math.sin(t * 22) * 9 if active else math.sin(t) * 1.5
        tail = QPainterPath(QPointF(112, 67))
        tail.cubicTo(151, 75 + wag, 151, 42 + wag, 132, 44 + wag)
        tail.cubicTo(140, 63, 118, 53, 112, 67)
        p.drawPath(tail)
        p.setBrush(QColor('#fafbfc'))
        p.drawEllipse(QRectF(130, 42 + wag, 13, 10))
        p.setBrush(QColor('#303944'))
        p.drawEllipse(QRectF(43, 47 - lift, 77, 34 + lift))
        p.setBrush(QColor('#fafbfc'))
        p.drawEllipse(QRectF(52, 49 - lift, 37, 33 + lift))
        # Raised front paw on completion; gentle tap during typing.
        for x, y in [(40, 71 + bob), (79, 70 - bob)]:
            if x == 79 and state == 'complete':
                y = 39 + math.sin(t * 9) * 3
            p.drawRoundedRect(QRectF(x, y, 22, 12), 6, 6)
        p.save()
        p.translate(66, 39 - lift + bob)
        if state == 'greet':
            p.rotate(14)
        p.setBrush(QColor('#303944'))
        p.drawPolygon(QPolygonF([QPointF(-26, -9), QPointF(-23, -34), QPointF(-6, -19)]))
        p.drawPolygon(QPolygonF([QPointF(9, -19), QPointF(26, -34), QPointF(28, -7)]))
        p.setBrush(QColor('#9b8990'))
        p.drawPolygon(QPolygonF([QPointF(-22, -13), QPointF(-21, -27), QPointF(-13, -17)]))
        p.drawPolygon(QPolygonF([QPointF(15, -16), QPointF(24, -27), QPointF(24, -12)]))
        p.setBrush(QColor('#303944'))
        p.drawEllipse(QRectF(-29, -20, 59, 47))
        p.setBrush(QColor('#fafbfc'))
        blaze = QPainterPath(QPointF(0, -20))
        blaze.lineTo(-7, 3); blaze.lineTo(-18, 17); blaze.quadTo(1, 35, 20, 17)
        blaze.lineTo(8, 3); blaze.closeSubpath()
        p.drawPath(blaze)
        # Eyes blink occasionally; no continuous jumping.
        p.setPen(QPen(QColor('#bfa778'), 3))
        blink = not active and self.animations and t % 5 > 4.8
        if blink:
            p.drawLine(-18, 0, -11, 0); p.drawLine(13, 0, 20, 0)
        else:
            p.drawPoint(-15, -1); p.drawPoint(16, -1)
        p.setPen(Qt.NoPen); p.setBrush(QColor('#202b35'))
        p.drawEllipse(QRectF(-5, 11, 11, 7))
        p.setPen(QPen(QColor('#586575'), 1))
        p.drawArc(QRectF(-6, 15, 13, 7), 180 * 16, 180 * 16)
        p.restore()
        if state == 'complete':
            p.setPen(QPen(QColor('#22a06b'), 3))
            p.drawLine(110, 21, 116, 27); p.drawLine(116, 27, 128, 13)


class DesktopPetWindow(QWidget):
    """Parentless tool window: stays visible when the workspace is minimized."""
    def __init__(self, controller):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.controller = controller
        self.setWindowTitle('边牧桌面小伙伴')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(160, 108)
        self.dog = Collie(self)
        self.dog.setGeometry(0, 12, 160, 92)
        self.dog.installEventFilter(self)
        self.drag_origin = None
        self.start_position = None
        self.dog.setToolTip('拖动移动边牧；右键打开设置、收回侧栏或显示主窗口')
        screen = QApplication.primaryScreen().availableGeometry()
        x = controller.settings.value('pet_x', screen.right() - 180, type=int)
        y = controller.settings.value('pet_y', screen.bottom() - 130, type=int)
        screens = [item.availableGeometry() for item in QApplication.screens()]
        target = next((item for item in screens if item.contains(QPoint(x, y))), screen)
        self.move(max(target.left(), min(x, target.right() - self.width() + 1)),
                  max(target.top(), min(y, target.bottom() - self.height() + 1)))

    def eventFilter(self, obj, event):
        if obj is self.dog:
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self.drag_origin = event.globalPosition().toPoint()
                self.start_position = self.pos()
            elif event.type() == QEvent.MouseMove and self.drag_origin is not None:
                offset = event.globalPosition().toPoint() - self.drag_origin
                if offset.manhattanLength() >= QApplication.startDragDistance():
                    self.move(self.start_position + offset)
                    return True
            elif event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self.drag_origin = None
                # Keep the pet recoverable if dragged beyond a monitor edge.
                screen = (QApplication.screenAt(self.frameGeometry().center())
                          or QApplication.primaryScreen()).availableGeometry()
                self.move(max(screen.left(), min(self.x(), screen.right() - self.width() + 1)),
                          max(screen.top(), min(self.y(), screen.bottom() - self.height() + 1)))
                self.controller.settings.setValue('pet_x', self.x())
                self.controller.settings.setValue('pet_y', self.y())
        return super().eventFilter(obj, event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction('边牧与输入声音设置', self.controller.show_settings)
        def show_workspace():
            window = self.controller.parent()
            window.showNormal()
            window.raise_()
            window.activateWindow()
        menu.addAction('显示项目工具', show_workspace)
        menu.addAction('收回到软件侧栏', lambda: self.controller._option('floating', False))
        menu.addAction('隐藏边牧', lambda: self.controller._option('visible', False))
        menu.exec(event.globalPos())


class CompanionController(QObject):
    def __init__(self, parent, settings=None):
        super().__init__(parent)
        self.settings = settings or QSettings('imbingo', 'ProjectManageCompanion')
        self.dog = Collie(parent)
        self.listener = None
        self.global_ready = False
        self.last = {'keyboard': 0.0, 'mouse': 0.0}
        self.effects = {}
        self.temp = None
        self.audio_error = ''
        self.failure = ''
        self._shutdown = False
        self.enabled = self.flag('sound', False)
        self.global_enabled = False  # Every launch requires explicit opt-in.
        self.dog.animations = self.flag('animations', True)
        if not self.dog.animations:
            self.dog.timer.stop()
        self.pet_window = DesktopPetWindow(self)
        self._sync_appearance()
        QApplication.instance().installEventFilter(self)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def flag(self, key, default):
        return self.settings.value(key, default, type=bool)

    def eventFilter(self, obj, event):
        if not self.global_enabled:
            if event.type() == QEvent.MouseButtonPress:
                self.input('mouse')
            elif event.type() == QEvent.KeyPress:
                self.input('keyboard')
        return False

    def prepare_audio(self):
        if self.effects or self.audio_error:
            return
        try:
            from PySide6.QtMultimedia import QSoundEffect, QMediaDevices
            if not QMediaDevices.audioOutputs():
                raise RuntimeError('没有可用的音频输出设备')
            self.temp = tempfile.TemporaryDirectory(prefix='project-manage-sounds-')
            for kind in ('mouse', 'keyboard'):
                path = Path(self.temp.name) / f'{kind}.wav'
                write_click(path, kind)
                effect = QSoundEffect(self)
                effect.setSource(QUrl.fromLocalFile(str(path)))
                effect.setLoopCount(1)
                self.effects[kind] = effect
        except Exception as exc:
            self.audio_error = str(exc)

    def input(self, kind):
        if kind not in self.last:
            return
        now = time.monotonic()
        if now - self.last[kind] < 0.04:
            return
        self.last[kind] = now
        if not self.flag(kind, True):
            return
        self.react(kind)
        if self.enabled:
            self.prepare_audio()
            effect = self.effects.get(kind)
            if effect:
                effect.setVolume(self.settings.value('volume', 20, type=int) / 100)
                effect.play()

    def set_global(self, enabled):
        if not enabled:
            self.global_enabled = False
            self.global_ready = False
            if self.listener:
                self.listener.stop()
            return
        if sys.platform != 'win32':
            self.failure = '全局监听仅支持 Windows，当前仅在本软件内反馈。'
            return
        if self.listener and self.listener.isRunning():
            self.failure = '监听正在停止，请稍后重新开启。'
            return
        self.failure = ''
        self.global_enabled = True
        self.listener = WindowsInputListener(self)
        self.listener.activity.connect(self._global_input)
        self.listener.ready.connect(self._ready)
        self.listener.failed.connect(self._failed)
        self.listener.finished.connect(self._finished)
        self.listener.start()

    def _global_input(self, kind):
        if self.global_enabled and self.sender() is self.listener:
            self.input(kind)

    def _ready(self):
        if self.global_enabled and self.sender() is self.listener:
            self.global_ready = True

    def _failed(self, message):
        if self.sender() is not self.listener:
            return
        self.failure = message
        self.global_ready = False
        self.global_enabled = False

    def _finished(self):
        if self.sender() is not self.listener:
            return
        self.global_ready = False
        self.global_enabled = False

    def react(self, state):
        self.dog.react(state)
        self.pet_window.dog.react(state)

    def _sync_appearance(self):
        visible = self.flag('visible', True)
        floating = self.flag('floating', False)
        self.dog.setVisible(visible and not floating)
        self.pet_window.setVisible(visible and floating)
        for dog, intended_visible in ((self.dog, visible and not floating),
                                      (self.pet_window.dog, visible and floating)):
            dog.animations = self.flag('animations', True)
            if dog.animations and intended_visible:
                dog.timer.start(50)
            else:
                dog.timer.stop()
            dog.update()

    def shutdown(self):
        if self._shutdown:
            return
        self._shutdown = True
        self.global_enabled = False
        self.global_ready = False
        if self.listener:
            self.listener.stop()
            self.listener.wait()  # Hook thread always removes its hooks in finally.
        for effect in self.effects.values():
            effect.stop()
        QApplication.instance().removeEventFilter(self)
        self.dog.timer.stop()
        self.pet_window.dog.timer.stop()
        self.pet_window.close()
        self.pet_window.deleteLater()

    def show_settings(self):
        dialog = QDialog(self.pet_window if self.pet_window.isVisible() else self.parent())
        dialog.setWindowTitle('边牧与输入声音')
        dialog.resize(440, 440)
        layout = QVBoxLayout(dialog)
        intro = QLabel('边牧回应操作；声音为本地合成的鼠标 / 键盘声，无狗叫。\n全局反馈仅在本软件运行期间生效，每次启动需手动开启。')
        intro.setWordWrap(True); layout.addWidget(intro)
        for label, key, default in [('显示边牧', 'visible', True), ('桌面浮窗（置顶、可拖动）', 'floating', False),
                                     ('边牧动作', 'animations', True),
                                     ('开启操作声音', 'sound', False), ('键盘敲击声', 'keyboard', True),
                                     ('鼠标点击声', 'mouse', True)]:
            box = QCheckBox(label)
            box.setChecked(self.flag(key, default))
            box.toggled.connect(lambda checked, k=key: self._option(k, checked))
            layout.addWidget(box)
        global_box = QCheckBox('全局反馈（包括其他软件的鼠标和键盘操作）')
        global_box.setChecked(self.global_enabled)
        global_box.setEnabled(sys.platform == 'win32')
        global_box.toggled.connect(self.set_global)
        layout.addWidget(global_box)
        privacy = QLabel('仅接收按下事件，不读取或保存按键字符、坐标及窗口内容。\n不随系统启动；Windows 安全桌面或更高权限程序可能无法反馈。')
        privacy.setWordWrap(True); layout.addWidget(privacy)
        volume = QSlider(Qt.Horizontal); volume.setRange(0, 100)
        volume.setValue(self.settings.value('volume', 20, type=int))
        layout.addWidget(QLabel('音量'))
        volume.valueChanged.connect(lambda value: self.settings.setValue('volume', value))
        layout.addWidget(volume)
        row = QHBoxLayout()
        for kind, label in [('mouse', '试听鼠标'), ('keyboard', '试听键盘')]:
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, k=kind: self.preview(k))
            row.addWidget(button)
        layout.addLayout(row)
        status = QLabel(); status.setWordWrap(True); layout.addWidget(status)
        def refresh_status():
            state = '已开启全局反馈' if self.global_ready else ('正在连接全局监听…' if self.global_enabled else '全局反馈已关闭；仅本软件内反馈')
            status.setText(self.failure or self.audio_error or state)
            global_box.blockSignals(True); global_box.setChecked(self.global_enabled); global_box.blockSignals(False)
        timer = QTimer(dialog); timer.timeout.connect(refresh_status); timer.start(200); refresh_status()
        close = QPushButton('关闭设置'); close.clicked.connect(dialog.accept); layout.addWidget(close)
        dialog.exec()
        timer.stop()
        dialog.deleteLater()

    def _option(self, key, checked):
        self.settings.setValue(key, checked)
        if key in ('visible', 'floating', 'animations'):
            self._sync_appearance()
        if key == 'sound':
            self.enabled = checked
            if not checked:
                for effect in self.effects.values(): effect.stop()
            else:
                self.audio_error = ''
                self.prepare_audio()

    def preview(self, kind):
        # A deliberate audition works even when regular operation sounds are muted.
        self.audio_error = ''
        self.prepare_audio()
        effect = self.effects.get(kind)
        if effect:
            effect.setVolume(self.settings.value('volume', 20, type=int) / 100)
            effect.play()

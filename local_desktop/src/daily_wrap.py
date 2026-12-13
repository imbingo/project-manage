"""Read-only daily recap; optional next step stays outside workspace schema."""
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QScrollArea, QVBoxLayout)
from PySide6.QtCore import Qt
from .models import today


def daily_summary(workspace, day):
    logs = [(p, log) for p in workspace.projects for log in p.dailyLogs if log.date == day]
    completed = [(p, task) for p in workspace.projects for task in p.tasks
                 if task.status == 'Closed' and task.completedDate == day]
    return logs, completed


def show_daily_wrap(parent, workspace, settings):
    day = today()
    logs, completed = daily_summary(workspace, day)
    dialog = QDialog(parent)
    dialog.setWindowTitle(f'今日收工 · {day}')
    dialog.resize(550, 560)
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea(); scroll.setWidgetResizable(True)
    card = QFrame(); card.setStyleSheet('QFrame { background:white; color:#243746; }')
    content = QVBoxLayout(card); content.setContentsMargins(24, 24, 24, 24)
    for text in [f'今日收工 · {day}', '范围：全部项目',
                 f'今日已写日报 {len(logs)} 条 · 今日完成 {len(completed)} 项', '今天的进展']:
        content.addWidget(QLabel(text))
    for project, log in logs:
        label = QLabel(f'• {project.name}：{log.actualText or "已记录进度"}'
                       + (f'（延期：{log.delayReason}）' if log.delayReason else ''))
        label.setWordWrap(True); content.addWidget(label)
    if not logs: content.addWidget(QLabel('今天暂无日报记录。'))
    if completed:
        content.addWidget(QLabel('今日完成'))
        for project, task in completed:
            label = QLabel(f'✓ {project.name} / {task.title}')
            label.setWordWrap(True); content.addWidget(label)
    content.addWidget(QLabel('明天先做'))
    next_step = QLineEdit(settings.value(f'wrap/{day}', '', type=str))
    next_step.setPlaceholderText('留给明天的一件事（可选）')
    content.addWidget(next_step)
    content.addWidget(QLabel('今天辛苦啦，明天继续。'))
    content.addStretch()
    for label in card.findChildren(QLabel):
        label.setTextFormat(Qt.PlainText)
    scroll.setWidget(card); layout.addWidget(scroll)
    layout.addWidget(QLabel('仅汇总已有记录，不自动修改任务或日报。'))
    actions = QHBoxLayout(); layout.addLayout(actions)
    status = QLabel(''); layout.addWidget(status)
    def save():
        path, _ = QFileDialog.getSaveFileName(dialog, '保存收工卡片', f'收工卡片-{day}.png', 'PNG (*.png)')
        if not path: return
        if not path.lower().endswith('.png'): path += '.png'
        if not card.grab().save(path, 'PNG'):
            status.setText('保存失败，请选择可写入的位置。')
            return
        settings.setValue(f'wrap/{day}', next_step.text())
        status.setText('卡片已保存。')
    save_button = QPushButton('保存卡片'); save_button.clicked.connect(save)
    close = QPushButton('关闭'); close.clicked.connect(dialog.accept)
    actions.addStretch(); actions.addWidget(close); actions.addWidget(save_button)
    dialog.exec()
    dialog.deleteLater()

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton, QTableWidget

import src.app as app_module
from src.app import DailyDialog, MainWindow, TaskDialog, TaskPlanWidget
from src.models import DailyLog, ProgressEntry, Project, Task, Workspace, today


def app():
    return QApplication.instance() or QApplication([])


def window_for_workspace(monkeypatch, workspace):
    app()
    monkeypatch.setattr(app_module, "load_workspace", lambda: workspace)
    monkeypatch.setattr(app_module, "save_workspace", lambda _workspace: None)
    return MainWindow()


def workspace_with_tasks() -> Workspace:
    first = Task(
        id="task-a",
        title="任务 A",
        responsible="负责人甲",
        startDate=today(),
        duration=4,
        status="Ongoing",
        progressEntries=[
            ProgressEntry(entryDate="2026-01-01", plannedProgress=25, actualProgress=15),
            ProgressEntry(entryDate="2026-01-02", plannedProgress=70, actualProgress=45),
        ],
    )
    second = Task(
        id="task-b",
        title="任务 B",
        responsible="负责人乙",
        startDate=today(),
        duration=4,
        status="Ongoing",
        progressEntries=[ProgressEntry(entryDate="2026-01-02", plannedProgress=55, actualProgress=35)],
    )
    project = Project(id="project-a", name="项目", tasks=[first, second])
    return Workspace(selectedProjectId=project.id, selectedDate=today(), projects=[project])


def test_daily_dialog_blocks_accept_for_delay_without_reason(monkeypatch):
    project = workspace_with_tasks().projects[0]
    dialog = DailyDialog(project, selected_task_id="task-a")
    monkeypatch.setattr(app_module, "show_warning", lambda *_args: None)
    dialog.result.setCurrentText("延期")

    dialog.accept()

    assert QDialog.result(dialog) != QDialog.Accepted


def test_new_daily_dialog_prefills_and_updates_progress_on_task_change():
    project = workspace_with_tasks().projects[0]
    dialog = DailyDialog(project, selected_task_id="task-a")

    assert (dialog.planned.value(), dialog.actual.value()) == (70, 45)

    dialog.task.setCurrentIndex(dialog.task.findData("task-b"))

    assert (dialog.planned.value(), dialog.actual.value()) == (55, 35)
    assert dialog.responsible.text() == "负责人乙"


def test_new_daily_dialog_preserves_planned_progress_when_latest_actual_is_complete():
    project = workspace_with_tasks().projects[0]
    task = project.tasks[0]
    task.progressEntries.append(ProgressEntry(entryDate="2026-01-03", plannedProgress=80, actualProgress=100))

    dialog = DailyDialog(project, selected_task_id=task.id)

    assert (dialog.planned.value(), dialog.actual.value()) == (80, 100)


def test_edit_daily_dialog_keeps_progress_values_when_task_changes():
    project = workspace_with_tasks().projects[0]
    log = DailyLog(taskId="task-a", plannedProgress=28, actualProgress=19, responsible="原负责人")
    dialog = DailyDialog(project, log=log)

    dialog.task.setCurrentIndex(dialog.task.findData("task-b"))

    assert (dialog.planned.value(), dialog.actual.value()) == (28, 19)
    assert dialog.responsible.text() == "负责人乙"


def test_daily_result_and_actual_progress_stay_linked():
    project = workspace_with_tasks().projects[0]
    dialog = DailyDialog(project, selected_task_id="task-a")
    dialog.actual.setValue(60)

    dialog.result.setCurrentText("完成")
    assert dialog.actual.value() == 100
    assert dialog.planned.value() == 70

    dialog.actual.setValue(75)
    assert dialog.result.currentText() == "部分完成"

    dialog.actual.setValue(100)
    assert dialog.result.currentText() == "完成"
    dialog.result.setCurrentText("延期")
    dialog.actual.setValue(90)
    assert dialog.result.currentText() == "延期"


def test_task_dialog_start_duration_and_end_dates_sync_both_directions():
    project = workspace_with_tasks().projects[0]
    dialog = TaskDialog(project, selected_date="2026-06-01")

    dialog.start.setDate(QDate.fromString("2026-06-05", "yyyy-MM-dd"))
    assert dialog.end.date().toString("yyyy-MM-dd") == "2026-06-07"
    dialog.duration.setValue(5)
    assert dialog.end.date().toString("yyyy-MM-dd") == "2026-06-09"

    dialog.end.setDate(QDate.fromString("2026-06-12", "yyyy-MM-dd"))
    assert dialog.duration.value() == 8
    dialog.end.setDate(QDate.fromString("2026-06-01", "yyyy-MM-dd"))
    assert dialog.end.date().toString("yyyy-MM-dd") == "2026-06-05"
    assert dialog.duration.value() == 1
    assert dialog.values()["duration"] == 1


def test_task_dialog_clamps_end_date_to_maximum_duration():
    project = workspace_with_tasks().projects[0]
    dialog = TaskDialog(project, selected_date="2026-06-01")
    start_date = dialog.start.date()

    dialog.end.setDate(start_date.addDays(1500))

    assert dialog.duration.value() == 999
    assert dialog.end.date() == start_date.addDays(998)


def test_task_dialog_responsible_completer_uses_people_list():
    project = workspace_with_tasks().projects[0]
    dialog = TaskDialog(project, people=["负责人甲", "负责人乙"])

    assert dialog.responsible.completer().filterMode() == Qt.MatchContains
    assert dialog.responsible.completer().caseSensitivity() == Qt.CaseInsensitive


def test_hide_closed_keeps_closed_parent_with_open_descendant():
    parent = Task(id="closed-parent", title="父", status="Closed", startDate=today())
    closed_leaf = Task(id="closed-leaf", title="已完成叶子", parentId=parent.id, status="Closed", startDate=today())
    open_child = Task(id="open-child", title="未完成子项", parentId=parent.id, status="Ongoing", startDate=today())
    project = Project(id="project", tasks=[parent, closed_leaf, open_child])
    plan = TaskPlanWidget()
    plan.hide_closed = True

    plan.set_project(project, today(), parent.id)

    assert [task.id for task, _depth in plan.rows] == [parent.id, open_child.id]


def test_hide_closed_ancestor_walk_stops_on_parent_cycle():
    first = Task(id="cycle-a", title="A", parentId="cycle-b", status="Ongoing", startDate=today())
    second = Task(id="cycle-b", title="B", parentId="cycle-a", status="Closed", startDate=today())
    project = Project(id="cycle-project", tasks=[first, second])
    plan = TaskPlanWidget()
    plan.hide_closed = True

    plan.set_project(project, today())

    assert plan.rows == []


def test_overview_write_daily_keeps_overview_page(monkeypatch):
    window = window_for_workspace(monkeypatch, workspace_with_tasks())
    window.navigate_to("总览")
    page = window.page_stack.currentWidget()
    table = page.findChild(QTableWidget)
    assert table.rowCount()
    table.selectRow(0)
    window.add_daily = lambda: None

    next(button for button in page.findChildren(QPushButton) if button.text() == "写日报").click()

    assert window.active_page_name == "总览"
    assert window.selected_task_id == "task-a"
    window.close()


def test_overview_write_daily_cancel_refreshes_plan_selection(monkeypatch):
    window = window_for_workspace(monkeypatch, workspace_with_tasks())
    window.navigate_to("总览")
    page = window.page_stack.currentWidget()
    page.findChild(QTableWidget).selectRow(0)
    monkeypatch.setattr(app_module.DailyDialog, "exec", lambda _dialog: QDialog.Rejected)

    next(button for button in page.findChildren(QPushButton) if button.text() == "写日报").click()

    assert window.active_page_name == "总览"
    assert window.plan.selected_task_id == "task-a"
    window.close()


def test_overview_edit_task_cancel_refreshes_plan_selection(monkeypatch):
    window = window_for_workspace(monkeypatch, workspace_with_tasks())
    window.navigate_to("总览")
    page = window.page_stack.currentWidget()
    page.findChild(QTableWidget).selectRow(0)
    monkeypatch.setattr(app_module.TaskDialog, "exec", lambda _dialog: QDialog.Rejected)

    next(button for button in page.findChildren(QPushButton) if button.text() == "编辑任务").click()

    assert window.active_page_name == "总览"
    assert window.plan.selected_task_id == "task-a"
    window.close()


def test_task_table_search_survives_refresh(monkeypatch):
    window = window_for_workspace(monkeypatch, workspace_with_tasks())
    window.navigate_to("任务表格")
    page = window.page_stack.currentWidget()
    search = next(field for field in page.findChildren(QLineEdit) if field.placeholderText().startswith("搜索"))
    search.setText("负责人甲")

    window.refresh()

    page = window.page_stack.currentWidget()
    restored = next(field for field in page.findChildren(QLineEdit) if field.placeholderText().startswith("搜索"))
    assert restored.text() == "负责人甲"
    window.close()


def test_table_scroll_survives_two_synchronous_refreshes(monkeypatch):
    workspace = workspace_with_tasks()
    project = workspace.projects[0]
    project.tasks.extend(
        Task(
            id=f"scroll-task-{index}",
            title=f"滚动任务 {index}",
            startDate=today(),
            duration=1,
            status="Open",
        )
        for index in range(80)
    )
    window = window_for_workspace(monkeypatch, workspace)
    window.show()
    window.navigate_to("任务表格")
    QApplication.processEvents()
    table = window.page_stack.currentWidget().findChild(QTableWidget)
    saved_scroll = table.verticalScrollBar().maximum()
    assert saved_scroll > 0
    table.verticalScrollBar().setValue(saved_scroll)

    window.refresh()
    window.refresh()
    QApplication.processEvents()

    restored = window.page_stack.currentWidget().findChild(QTableWidget)
    assert restored.verticalScrollBar().value() == saved_scroll
    window.close()


def test_inbox_quick_add_creates_quick_record(monkeypatch):
    window = window_for_workspace(monkeypatch, workspace_with_tasks())
    window.navigate_to("待归档任务")
    field = window.page_stack.currentWidget().findChild(QLineEdit, "inboxQuickAdd")
    field.setText("快速收集的想法")

    field.returnPressed.emit()

    assert len(window.workspace.inboxTasks) == 1
    assert window.workspace.inboxTasks[0].title == "快速收集的想法"
    assert window.workspace.inboxTasks[0].source == "快速记录"
    window.close()


def test_ctrl_wheel_changes_gantt_zoom_within_bounds():
    plan = TaskPlanWidget()
    original = plan.day_width
    event = QWheelEvent(
        QPointF(700, 120),
        QPointF(700, 120),
        QPoint(),
        QPoint(0, 120),
        Qt.NoButton,
        Qt.ControlModifier,
        Qt.ScrollUpdate,
        False,
    )

    plan.wheelEvent(event)

    assert plan.day_width == original + 8
    plan.day_width = 120
    plan.wheelEvent(event)
    assert plan.day_width == 120
    zoom_out = QWheelEvent(
        QPointF(700, 120),
        QPointF(700, 120),
        QPoint(),
        QPoint(0, -120),
        Qt.NoButton,
        Qt.ControlModifier,
        Qt.ScrollUpdate,
        False,
    )
    for _ in range(20):
        plan.wheelEvent(zoom_out)
    assert plan.day_width == 24

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLineEdit, QPushButton, QTableWidget

import src.app as app_module
from src.app import DailyDialog, MainWindow, TaskDialog, TaskPlanWidget
from src.models import ArchiveItem, DailyLog, InboxTask, ProgressEntry, Project, Task, Workspace, today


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


def test_archive_edit_dialog_keeps_page_state(monkeypatch):
    workspace = workspace_with_tasks()
    project = workspace.projects[0]
    project.archives = [
        ArchiveItem(
            id=f"archive-{index}",
            date=today(),
            type="实验数据",
            title=f"档案记录 {index}",
            keywords="共同关键词",
            status="已归档",
        )
        for index in range(20)
    ]
    window = window_for_workspace(monkeypatch, workspace)
    window.resize(900, 600)
    window.show()
    window.navigate_to("项目档案")
    QApplication.processEvents()
    page = window.page_stack.currentWidget()
    search = next(field for field in page.findChildren(QLineEdit) if field.placeholderText().startswith("搜索档案"))
    combos = page.findChildren(QComboBox)
    type_filter = next(combo for combo in combos if combo.findText("全部类型") >= 0)
    status_filter = next(combo for combo in combos if combo.findText("全部状态") >= 0)
    search.setText("共同关键词")
    type_filter.setCurrentText("实验与数据")
    status_filter.setCurrentText("已归档")
    table = page.findChild(QTableWidget)
    selected_row = table.rowCount() - 1
    table.selectRow(selected_row)
    table.verticalScrollBar().setValue(table.verticalScrollBar().maximum())
    selected_archive_id = table.item(selected_row, 0).data(Qt.UserRole)
    assert table.verticalScrollBar().value() > 0

    dialogs = []
    original_values = app_module.ArchiveDialog.values
    monkeypatch.setattr(app_module.ArchiveDialog, "exec", lambda dialog: dialogs.append(dialog) or QDialog.Accepted)
    monkeypatch.setattr(
        app_module.ArchiveDialog,
        "values",
        lambda dialog: {**original_values(dialog), "date": "2099-01-01"},
    )
    next(button for button in page.findChildren(QPushButton) if button.text() == "编辑档案").click()
    QApplication.processEvents()

    restored_page = window.page_stack.currentWidget()
    restored_search = next(field for field in restored_page.findChildren(QLineEdit) if field.placeholderText().startswith("搜索档案"))
    restored_combos = restored_page.findChildren(QComboBox)
    restored_type = next(combo for combo in restored_combos if combo.findText("全部类型") >= 0)
    restored_status = next(combo for combo in restored_combos if combo.findText("全部状态") >= 0)
    restored_table = restored_page.findChild(QTableWidget)
    assert dialogs and dialogs[0].parentWidget() is page
    assert restored_search.text() == "共同关键词"
    assert restored_type.currentText() == "实验与数据"
    assert restored_status.currentText() == "已归档"
    assert restored_table.item(restored_table.currentRow(), 0).data(Qt.UserRole) == selected_archive_id
    assert restored_table.verticalScrollBar().value() > 0
    window.close()


def test_inbox_edit_dialog_keeps_page_state(monkeypatch):
    workspace = workspace_with_tasks()
    workspace.projects.append(Project(id="project-b", name="第二项目"))
    workspace.inboxTasks = [
        InboxTask(id=f"inbox-{index}", title=f"待归档记录 {index}", source="测试")
        for index in range(20)
    ]
    window = window_for_workspace(monkeypatch, workspace)
    window.resize(900, 600)
    window.show()
    window.navigate_to("待归档任务")
    QApplication.processEvents()
    page = window.page_stack.currentWidget()
    quick_add = page.findChild(QLineEdit, "inboxQuickAdd")
    quick_add.setText("不应恢复的草稿")
    target_project = next(combo for combo in page.findChildren(QComboBox) if combo.findText("第二项目") >= 0)
    target_project.setCurrentText("第二项目")
    table = page.findChild(QTableWidget)
    selected_row = table.rowCount() - 1
    table.selectRow(selected_row)
    table.verticalScrollBar().setValue(table.verticalScrollBar().maximum())
    selected_item_id = table.item(selected_row, 0).data(Qt.UserRole)
    assert table.verticalScrollBar().value() > 0

    dialogs = []
    original_values = app_module.InboxTaskDialog.values
    monkeypatch.setattr(app_module.InboxTaskDialog, "exec", lambda dialog: dialogs.append(dialog) or QDialog.Accepted)
    monkeypatch.setattr(
        app_module.InboxTaskDialog,
        "values",
        lambda dialog: {**original_values(dialog), "createdDate": "2099-01-01"},
    )
    next(button for button in page.findChildren(QPushButton) if button.text() == "编辑").click()
    QApplication.processEvents()

    restored_page = window.page_stack.currentWidget()
    restored_quick_add = restored_page.findChild(QLineEdit, "inboxQuickAdd")
    restored_target = next(combo for combo in restored_page.findChildren(QComboBox) if combo.findText("第二项目") >= 0)
    restored_table = restored_page.findChild(QTableWidget)
    assert dialogs and dialogs[0].parentWidget() is page
    assert restored_quick_add.text() == ""
    assert restored_target.currentText() == "第二项目"
    assert restored_table.item(restored_table.currentRow(), 0).data(Qt.UserRole) == selected_item_id
    assert restored_table.verticalScrollBar().value() > 0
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

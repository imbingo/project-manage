from pathlib import Path

from openpyxl import load_workbook
from pptx import Presentation
from PySide6.QtWidgets import QApplication

import src.app as ui
from src.import_export import _next_week_tasks, export_weekly_report_excel, export_project_briefing_ppt
from src.metrics import days_between
from src.models import DailyLog, ProgressEntry, Project, Task, Workspace
from src.operations import latest_entry, save_daily_log
from test_regressions import window_for_workspace


def test_move_completion_log_reopens_original_task():
    a = Task(id="a", status="Closed", completedDate="2026-06-02", progressEntries=[ProgressEntry("2026-06-01", 50, 20), ProgressEntry("2026-06-02", 100, 100)])
    b = Task(id="b")
    log = DailyLog(taskId="a", date="2026-06-02", actualProgress=100)
    project = Project(tasks=[a, b], dailyLogs=[log])
    save_daily_log(Workspace(projects=[project]), project, log, {"taskId": "b"})
    assert (a.status, a.completedDate) == ("Ongoing", "")
    assert b.status == "Closed"


def test_move_log_date_uses_latest_remaining_progress():
    task = Task(id="a", status="Closed", completedDate="2026-06-03", progressEntries=[ProgressEntry("2026-06-02", 50, 20), ProgressEntry("2026-06-03", 100, 100)])
    log = DailyLog(taskId="a", date="2026-06-03", actualProgress=100)
    project = Project(tasks=[task], dailyLogs=[log])
    save_daily_log(Workspace(projects=[project]), project, log, {"date": "2026-06-01"})
    assert task.status == "Ongoing"
    assert task.completedDate == ""


def test_history_summary_status_and_risks_share_cutoff(tmp_path):
    task = Task(id="a", startDate="2026-06-01", duration=2, status="Closed", completedDate="2026-07-01", risk="H", progressEntries=[ProgressEntry("2026-06-07", 40, 20), ProgressEntry("2026-07-01", 100, 100)])
    project = Project(tasks=[task])
    target = tmp_path / "history.xlsx"
    export_weekly_report_excel(project, "2026-06-01", "2026-06-07", target)
    wb = load_workbook(target)
    assert wb["周报摘要"]["D3"].value == "20%"
    assert wb["任务进展"]["I2"].value == 20
    assert wb["任务进展"]["D2"].value == "进行中"
    assert any(row[0].value == "逾期未关闭" for row in wb["风险与延期"].iter_rows())
    wb.close()
    assert task.status == "Closed" and len(task.progressEntries) == 2


def test_next_week_includes_carryover_but_not_far_future():
    tasks = [Task(id="overdue", startDate="2026-05-01"), Task(id="next", startDate="2026-06-14"), Task(id="future", startDate="2026-12-01"), Task(id="closed", startDate="2026-06-08", status="Closed")]
    assert {t.id for t in _next_week_tasks(tasks, "2026-06-07")} == {"overdue", "next"}


def test_switch_daily_task_updates_owner_and_allows_override():
    application = QApplication.instance() or QApplication([])
    project = Project(tasks=[Task(id="a", responsible="Alice"), Task(id="b", responsible="Bob"), Task(id="c", responsible="")])
    dialog = ui.DailyDialog(project, selected_task_id="a")
    dialog.task.setCurrentIndex(1)
    assert dialog.responsible.text() == "Bob"
    dialog.responsible.setText("Substitute")
    assert dialog.values()["responsible"] == "Substitute"
    dialog.task.setCurrentIndex(2)
    assert dialog.responsible.text() == ""


def test_ppt_overflow_contains_every_record_and_full_notes(tmp_path):
    tasks = [Task(id=f"t{i}", title=f"Task-{i}", startDate="2026-06-01", risk="H") for i in range(24)]
    logs = [DailyLog(taskId=t.id, date="2026-06-02", actualText=f"Completed-{i}", result="完成") for i, t in enumerate(tasks)]
    long_reason = "Detail " * 60 + "END-OF-REASON"
    logs.append(DailyLog(taskId=tasks[0].id, date="2026-06-03", result="延期", delayReason=long_reason))
    project = Project(tasks=tasks, dailyLogs=logs)
    target = tmp_path / "overflow.pptx"
    export_project_briefing_ppt(project, "2026-06-01", "2026-06-07", target)
    prs = Presentation(target)
    notes = "\n".join(s.notes_slide.notes_text_frame.text for s in prs.slides)
    assert len(prs.slides) > 5
    assert all(f"Completed-{i}" in notes for i in range(24))
    assert all(t.title in notes for t in tasks)
    assert long_reason in notes


def test_refresh_today_centers_long_timeline_without_changing_tasks(monkeypatch):
    monkeypatch.setattr(ui, "today", lambda: "2026-09-10")
    project = Project(id="p", tasks=[Task(id="a", startDate="2026-01-01"), Task(id="b", startDate="2026-12-31")])
    workspace = Workspace(projects=[project], selectedProjectId="p", selectedDate="2026-06-01")
    window = window_for_workspace(monkeypatch, workspace)
    window.resize(1366, 768)
    window.show()
    QApplication.processEvents()
    window.refresh_today_button.click()
    QApplication.processEvents()
    assert workspace.selectedDate == "2026-09-10"
    chart = window.plan
    assert chart.dates[0] < "2026-01-01" and chart.dates[-1] > "2026-12-31"
    today_x = (days_between(chart.dates[0], "2026-09-10") + 0.5) * chart.day_width - chart.horizontalScrollBar().value()
    assert abs(today_x - (chart.viewport().width() - chart.left_width) / 2) <= 1
    assert chart.viewport().height() >= 300
    assert window.page_widgets["任务计划"].verticalScrollBar().maximum() == 0
    assert chart.horizontalScrollBar().maximum() > 0
    chart.horizontalScrollBar().setValue(100)
    window.persist()
    assert chart.horizontalScrollBar().value() == 100
    window.close()


def test_bootstrap_prepares_only_when_needed(tmp_path, monkeypatch):
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location("bootstrap", Path(__file__).parents[1] / "bootstrap.py")
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)
    (tmp_path / "requirements.txt").write_text("python-pptx>=1.0.0")
    python = tmp_path / "python.exe"
    python.touch()
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap, "ENV", tmp_path)
    monkeypatch.setattr(bootstrap, "PYTHON", python)
    calls = []
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda args, **kw: (calls.append(args) or types.SimpleNamespace(returncode=0)))
    bootstrap.prepare()
    assert any("pip" in args for args in calls)
    calls.clear()
    bootstrap.prepare()
    assert not any("pip" in args for args in calls)


def test_task_delete_requires_explicit_selection_and_removes_related_records(monkeypatch):
    child = Task(id="child", parentId="parent", title="Child")
    parent = Task(id="parent", title="Parent")
    other = Task(id="other", title="Other")
    project = Project(
        id="p",
        tasks=[parent, child, other],
        dailyLogs=[DailyLog(id="parent-log", taskId="parent"), DailyLog(id="child-log", taskId="child"), DailyLog(id="other-log", taskId="other")],
    )
    workspace = Workspace(projects=[project], selectedProjectId="p")
    window = window_for_workspace(monkeypatch, workspace)

    assert window.selected_task_id is None
    assert not window.plan_delete_task_button.isEnabled()
    assert not window.detail_delete_task_button.isEnabled()

    window.select_task_by_id("parent")
    assert window.plan_delete_task_button.isEnabled()
    monkeypatch.setattr(ui, "confirm", lambda *_args, **_kwargs: True)
    window.plan_delete_task_button.click()

    assert [task.id for task in project.tasks] == ["other"]
    assert [log.id for log in project.dailyLogs] == ["other-log"]
    assert window.selected_task_id is None
    assert not window.plan_delete_task_button.isEnabled()
    window.close()


def test_task_context_actions_copy_and_update_status(monkeypatch):
    project = Project(id="p", tasks=[Task(id="source", title="Source", responsible="Owner", risk="H", startDate="2026-06-01", duration=3, progressEntries=[ProgressEntry("2026-06-02", 60, 30)])])
    workspace = Workspace(selectedProjectId="p", selectedDate="2026-06-03", projects=[project])
    monkeypatch.setattr(ui, "load_workspace", lambda: workspace)
    monkeypatch.setattr(ui, "save_workspace", lambda _workspace: None)
    window = ui.MainWindow()
    source = project.tasks[0]

    window._copy_task(project, source)
    copied = project.tasks[-1]
    assert copied.title == "Source - 副本"
    assert copied.status == "Open"
    assert copied.responsible == "Owner"
    assert latest_entry(copied).actualProgress == 0

    window._set_task_status(project, source, "Closed")
    assert source.status == "Closed"
    assert source.completedDate == "2026-06-03"
    assert latest_entry(source).actualProgress == 100


def test_task_plan_exposes_context_menu_callback(monkeypatch):
    project = Project(id="p", tasks=[Task(id="t", title="Task")])
    monkeypatch.setattr(ui, "load_workspace", lambda: Workspace(selectedProjectId="p", projects=[project]))
    monkeypatch.setattr(ui, "save_workspace", lambda _workspace: None)
    window = ui.MainWindow()
    assert window.plan.on_task_context_menu == window.show_current_task_context_menu
    window.close()


def test_window_supports_compact_size_and_clean_title_actions(monkeypatch):
    monkeypatch.setattr(ui, "load_workspace", lambda: Workspace(projects=[Project(id="p")], selectedProjectId="p"))
    monkeypatch.setattr(ui, "save_workspace", lambda _workspace: None)
    window = ui.MainWindow()
    assert window.minimumWidth() <= 860
    assert window.minimumHeight() <= 600
    assert window.refresh_today_button.text() == ""
    assert not window.refresh_today_button.icon().isNull()
    assert not window.btn_win_max.icon().isNull()
    window.resize(900, 640)
    window._layout_resize_handles()
    assert window.width() == 900
    assert window.height() == 640
    assert len(window._resize_handles) == 8
    assert all(not handle.isHidden() for handle in window._resize_handles)
    right_handle = window._resize_handles[1]
    bottom_right_handle = window._resize_handles[7]
    assert right_handle.geometry().right() == window.width() - 1
    assert bottom_right_handle.geometry().bottomRight() == window.rect().bottomRight()
    window.close()

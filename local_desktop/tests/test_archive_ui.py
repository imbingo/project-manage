from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton, QTableWidget

from src import archive_fs
import src.app as app_module
from src.app import (
    ArchiveDialog,
    ArchiveImportDialog,
    MainWindow,
    ProjectDialog,
    TaskDialog,
    TaskPlanWidget,
    populate_archive_type_combo,
)
from src.archive_fs import ensure_project_tree
from src.models import ArchiveItem, InboxTask, Project, Task, Workspace


def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def make_window(monkeypatch, workspace: Workspace) -> MainWindow:
    qapp()
    monkeypatch.setattr(app_module, "load_workspace", lambda: workspace)
    monkeypatch.setattr(app_module, "save_workspace", lambda _workspace: None)
    return MainWindow()


def test_archive_import_dialog_suggests_category_and_defaults_project_task_and_copy(tmp_path):
    qapp()
    source = tmp_path / "raw_0312.csv"
    task = Task(id="task-1", title="测试任务")
    project = Project(id="project-1", name="项目", tasks=[task])
    workspace = Workspace(selectedProjectId=project.id, projects=[project])

    dialog = ArchiveImportDialog(
        workspace,
        [source],
        current_project_id=project.id,
        task_id=task.id,
    )

    assert dialog.values() == {
        "files": [(str(source), "实验与数据")],
        "projectId": project.id,
        "taskId": task.id,
        "move": False,
    }
    dialog.move_radio.setChecked(True)
    assert dialog.values()["move"] is True


def test_import_archive_files_copies_and_registers_archive_metadata(tmp_path, monkeypatch):
    source = tmp_path / "raw_0312.csv"
    source.write_text("value\n1\n", encoding="utf-8")
    task = Task(id="task-1", title="测试任务", responsible="负责人")
    project = Project(id="project-1", name="项目", tasks=[task])
    workspace = Workspace(
        selectedProjectId=project.id,
        archiveRoot=str(tmp_path / "archive-root"),
        projects=[project],
    )
    window = make_window(monkeypatch, workspace)
    monkeypatch.setattr(ArchiveImportDialog, "exec", lambda _dialog: QDialog.Accepted)
    monkeypatch.setattr(
        ArchiveImportDialog,
        "values",
        lambda _dialog: {
            "files": [(str(source), "实验与数据")],
            "projectId": project.id,
            "taskId": task.id,
            "move": False,
        },
    )
    monkeypatch.setattr(app_module, "show_info", lambda *_args, **_kwargs: None)

    window.import_archive_files([source], task.id)

    assert len(project.archives) == 1
    archive = project.archives[0]
    assert archive.title == source.stem
    assert archive.type == "实验与数据"
    assert archive.relatedTaskId == task.id
    assert archive.owner == task.responsible
    assert archive.status == "已归档"
    assert Path(archive.path).is_file()
    assert Path(archive.path).read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert source.exists()


def test_move_archive_import_relinks_existing_paths_across_projects(tmp_path, monkeypatch):
    source = tmp_path / "source.txt"
    source.write_text("data", encoding="utf-8")
    task = Task(id="task-1", title="测试任务", archivePath=str(source))
    archive = ArchiveItem(id="existing-archive", title="原有归档", path=str(source))
    project = Project(
        id="project-1",
        name="项目",
        tasks=[task],
        archives=[archive],
    )
    other_archive = ArchiveItem(id="other-archive", title="跨项目归档", path=str(source))
    other_project = Project(id="project-2", name="另一个项目", archives=[other_archive])
    workspace = Workspace(
        selectedProjectId=project.id,
        archiveRoot=str(tmp_path / "archive-root"),
        projects=[project, other_project],
    )
    window = make_window(monkeypatch, workspace)
    monkeypatch.setattr(ArchiveImportDialog, "exec", lambda _dialog: QDialog.Accepted)
    monkeypatch.setattr(
        ArchiveImportDialog,
        "values",
        lambda _dialog: {
            "files": [(str(source), "参考资料")],
            "projectId": project.id,
            "taskId": task.id,
            "move": True,
        },
    )
    monkeypatch.setattr(app_module, "show_info", lambda *_args, **_kwargs: None)

    window.import_archive_files([source], task.id)

    destination = Path(project.archives[-1].path)
    assert not source.exists()
    assert destination.is_file()
    assert archive.path == str(destination)
    assert task.archivePath == str(destination)
    assert other_archive.path == str(destination)
    window.close()


def test_import_dialog_defaults_to_the_project_owning_the_given_task(tmp_path, monkeypatch):
    task_a = Task(id="task-a", title="A任务")
    project_a = Project(id="project-a", name="项目A", tasks=[task_a])
    project_b = Project(id="project-b", name="项目B")
    workspace = Workspace(
        selectedProjectId=project_b.id,
        archiveRoot=str(tmp_path / "archive-root"),
        projects=[project_a, project_b],
    )
    window = make_window(monkeypatch, workspace)
    captured = {}

    def capture_dialog(dialog):
        captured["project_id"] = dialog.project_combo.currentData()
        captured["task_id"] = dialog.related_task_combo.currentData()
        return QDialog.Rejected

    monkeypatch.setattr(ArchiveImportDialog, "exec", capture_dialog)
    window.import_archive_files([tmp_path / "input.txt"], task_a.id)

    assert captured == {"project_id": project_a.id, "task_id": task_a.id}
    window.close()


def test_replace_import_preserves_local_archive_root(tmp_path, monkeypatch):
    local_root = r"\\local\archive"
    previous = Workspace(
        archiveRoot=local_root,
        projects=[Project(id="local", name="本地项目")],
    )
    imported = Workspace(
        archiveRoot=r"\\evil\share",
        projects=[Project(id="imported", name="导入项目")],
    )
    window = make_window(monkeypatch, previous)
    monkeypatch.setattr(
        app_module.QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(tmp_path / "import.json"), ""),
    )
    monkeypatch.setattr(
        app_module,
        "load_workspace_json",
        lambda _path: (imported, []),
    )
    monkeypatch.setattr(window, "_confirm_import_mode", lambda *_args: "replace")
    monkeypatch.setattr(app_module, "show_info", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(app_module, "show_error", lambda *_args, **_kwargs: None)

    window.import_json()

    assert window.workspace is imported
    assert window.workspace.archiveRoot == local_root
    window.close()


def test_task_plan_drop_associates_files_with_task_under_drop_point(tmp_path):
    qapp()
    source = tmp_path / "input.txt"
    source.write_text("data", encoding="utf-8")
    task = Task(id="task-1", title="测试任务")
    project = Project(id="project-1", name="项目", tasks=[task])
    widget = TaskPlanWidget()
    widget.set_project(project, "2026-06-01", task.id)
    received = []
    widget.on_task_selected = lambda task_id: received.append(("selected", task_id))
    widget.on_files_dropped = lambda paths, task_id: received.append((paths, task_id))
    mime_data = QMimeData()
    mime_data.setUrls([QUrl.fromLocalFile(str(source))])
    point = QPointF(20, widget.header_height + widget.row_height / 2)
    event = QDropEvent(
        point,
        Qt.CopyAction | Qt.MoveAction,
        mime_data,
        Qt.LeftButton,
        Qt.NoModifier,
    )

    widget.dropEvent(event)
    assert event.isAccepted()
    assert event.dropAction() == Qt.CopyAction
    assert received == [("selected", task.id)]
    QApplication.processEvents()

    assert len(received) == 2
    assert received[0] == ("selected", task.id)
    paths, task_id = received[1]
    assert [Path(path) for path in paths] == [source]
    assert task_id == task.id


def test_main_window_drop_defers_archive_import(tmp_path, monkeypatch):
    qapp()
    source = tmp_path / "input.txt"
    task = Task(id="task-1", title="测试任务")
    project = Project(id="project-1", name="项目", tasks=[task])
    window = make_window(
        monkeypatch,
        Workspace(selectedProjectId=project.id, projects=[project]),
    )
    window.selected_task_id = task.id
    received = []
    window.import_archive_files = lambda paths, task_id: received.append((paths, task_id))
    mime_data = QMimeData()
    mime_data.setUrls([QUrl.fromLocalFile(str(source))])
    event = QDropEvent(
        QPointF(0, 0),
        Qt.CopyAction | Qt.MoveAction,
        mime_data,
        Qt.LeftButton,
        Qt.NoModifier,
    )

    window.dropEvent(event)

    assert event.isAccepted()
    assert event.dropAction() == Qt.CopyAction
    assert received == []
    QApplication.processEvents()
    assert len(received) == 1
    paths, task_id = received[0]
    assert [Path(path) for path in paths] == [source]
    assert task_id == task.id
    window.close()


def test_archive_drag_enter_and_move_events_force_copy_action(monkeypatch):
    qapp()
    project = Project(id="project-1", name="项目")
    window = make_window(
        monkeypatch,
        Workspace(selectedProjectId=project.id, projects=[project]),
    )
    widget = TaskPlanWidget()
    mime_data = QMimeData()
    mime_data.setUrls([QUrl.fromLocalFile("/tmp/input.txt")])

    for target in (widget, window):
        for event_type, handler_name in (
            (QDragEnterEvent, "dragEnterEvent"),
            (QDragMoveEvent, "dragMoveEvent"),
        ):
            event = event_type(
                QPoint(0, 0),
                Qt.CopyAction | Qt.MoveAction,
                mime_data,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            getattr(target, handler_name)(event)
            assert event.isAccepted()
            assert event.dropAction() == Qt.CopyAction
    window.close()


def test_inbox_manual_archive_suggests_category_from_item_text(monkeypatch):
    qapp()
    project = Project(id="project-1", name="项目")
    inbox_item = InboxTask(id="inbox-1", title="设备手册整理", description="整理设备手册")
    window = make_window(
        monkeypatch,
        Workspace(
            selectedProjectId=project.id,
            projects=[project],
            inboxTasks=[inbox_item],
        ),
    )
    dialogs = []
    monkeypatch.setattr(QDialog, "exec", lambda dialog: dialogs.append(dialog) or QDialog.Rejected)

    window.open_inbox_view()
    inbox_dialog = dialogs[-1]
    inbox_dialog.findChild(QTableWidget).selectRow(0)
    archive_button = next(
        button for button in inbox_dialog.findChildren(QPushButton)
        if button.text() == "手动归档到项目"
    )
    archive_button.click()

    chooser = dialogs[-1]
    archive_type = next(
        combo for combo in chooser.findChildren(QComboBox)
        if combo.findText("参考资料") >= 0 and combo.count() == 7
    )
    assert archive_type.currentText() == "参考资料"
    window.close()


def test_archive_type_selectors_default_new_and_preserve_legacy_or_unknown():
    qapp()
    project = Project(id="project-1", name="项目")
    task_dialog = TaskDialog(project)
    assert task_dialog.archive_type.currentText() == "实验与数据"

    legacy_task_dialog = TaskDialog(project, Task(id="task-1", archiveType="实验数据"))
    assert legacy_task_dialog.archive_type.currentText() == "实验数据"
    assert legacy_task_dialog.archive_type.findText("实验数据") >= 0

    unknown_archive_dialog = ArchiveDialog(
        project,
        ArchiveItem(id="archive-1", type="导入的未知类型"),
    )
    assert unknown_archive_dialog.type.currentText() == "导入的未知类型"
    assert unknown_archive_dialog.type.findText("导入的未知类型") >= 0
    empty_archive_dialog = ArchiveDialog(
        project,
        ArchiveItem(id="archive-empty", type=""),
    )
    assert empty_archive_dialog.type.currentText() == ""
    assert empty_archive_dialog.values()["type"] == ""


def test_archive_type_combo_contains_seven_new_categories_and_defaults_to_experiment_data():
    qapp()
    combo = QComboBox()
    populate_archive_type_combo(combo)

    assert [combo.itemText(index) for index in range(combo.count())] == [
        "需求与方案",
        "设计与模型",
        "实验与数据",
        "汇报与会议",
        "交付与成果",
        "参考资料",
        "其他",
    ]
    assert combo.currentText() == "实验与数据"


def test_archive_page_filters_legacy_type_through_new_category_and_shows_other_reminder(monkeypatch):
    project = Project(
        id="project-1",
        name="项目",
        archives=[
            ArchiveItem(id="legacy", type="实验数据", title="旧类型"),
            ArchiveItem(id="new", type="实验与数据", title="新类型"),
            ArchiveItem(id="other-1", type="其他", title="待整理一"),
            ArchiveItem(id="other-2", type="未识别类型", title="待整理二"),
        ],
    )
    workspace = Workspace(selectedProjectId=project.id, projects=[project])
    window = make_window(monkeypatch, workspace)
    window.show()
    window.navigate_to("项目档案")
    QApplication.processEvents()

    page = window.page_stack.currentWidget()
    type_filter = next(
        combo for combo in page.findChildren(QComboBox)
        if combo.findText("全部类型") >= 0
    )
    table = page.findChild(QTableWidget)
    reminder = page.findChild(QPushButton, "archiveOtherReminder")
    assert reminder is not None
    assert reminder.text() == "有 2 个文件待整理（其他）"
    assert reminder.isVisible()

    type_filter.setCurrentText("实验与数据")
    assert table.rowCount() == 2
    assert {table.item(row, 2).text() for row in range(table.rowCount())} == {
        "实验数据",
        "实验与数据",
    }

    reminder.click()
    assert type_filter.currentText() == "其他"
    assert table.rowCount() == 2
    assert {table.item(row, 3).text() for row in range(table.rowCount())} == {
        "待整理一",
        "待整理二",
    }
    window.close()


def test_setting_archive_root_and_adding_project_creates_project_trees(tmp_path, monkeypatch):
    first = Project(id="project-1", name="项目一")
    workspace = Workspace(selectedProjectId=first.id, projects=[first])
    window = make_window(monkeypatch, workspace)

    assert window._set_archive_root(str(tmp_path / "archive-root"))
    assert first.archiveFolder == "项目一"
    assert {path.name for path in (tmp_path / "archive-root" / first.archiveFolder).iterdir()} == {
        "01_需求与方案",
        "02_设计与模型",
        "03_实验与数据",
        "04_汇报与会议",
        "05_交付与成果",
        "06_参考资料",
        "99_其他",
    }

    monkeypatch.setattr(ProjectDialog, "exec", lambda _dialog: QDialog.Accepted)
    monkeypatch.setattr(ProjectDialog, "values", lambda _dialog: {"name": "项目二"})
    window.add_project()

    second = workspace.projects[-1]
    assert second.archiveFolder == "项目二"
    assert (tmp_path / "archive-root" / second.archiveFolder).is_dir()
    window.close()


def test_edit_project_rename_failure_shows_requested_warning(tmp_path, monkeypatch):
    project = Project(id="project-1", name="旧项目")
    workspace = Workspace(
        selectedProjectId=project.id,
        archiveRoot=str(tmp_path / "archive-root"),
        projects=[project],
    )
    old_dir = ensure_project_tree(workspace, project)
    window = make_window(monkeypatch, workspace)
    monkeypatch.setattr(ProjectDialog, "exec", lambda _dialog: QDialog.Accepted)
    monkeypatch.setattr(ProjectDialog, "values", lambda _dialog: {"name": "新项目"})
    messages = []
    monkeypatch.setattr(
        app_module,
        "show_warning",
        lambda _parent, _title, message: messages.append(message),
    )

    def fail_rename(*_args):
        raise OSError("busy")

    monkeypatch.setattr(archive_fs.os, "rename", fail_rename)
    window.edit_project()

    assert project.name == "新项目"
    assert project.archiveFolder == "旧项目"
    assert old_dir.is_dir()
    assert messages == [
        "项目已改名，但归档文件夹未能同步改名（目标文件夹已存在或原文件夹被占用），仍使用原文件夹。"
    ]
    window.close()

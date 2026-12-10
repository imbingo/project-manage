from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import archive_fs
from src.archive_fs import (
    ARCHIVE_CATEGORIES,
    archive_file,
    category_folder,
    category_of,
    ensure_project_tree,
    project_dir,
    relink_paths,
    rename_project_folder,
    sanitize_name,
    suggest_category,
)
from src.import_export import normalize_workspace
from src.models import ArchiveItem, Project, Task, Workspace
from src.operations import merge_workspace
from src.storage import load_workspace, save_workspace


def make_workspace(root: Path, *projects: Project) -> Workspace:
    return Workspace(
        archiveRoot=str(root),
        selectedProjectId=projects[0].id if projects else None,
        projects=list(projects),
    )


def test_sanitize_name_handles_illegal_chars_trailing_dots_empty_reserved_and_length():
    assert sanitize_name('A<>:"/\\|?*B') == "A_________B"
    assert sanitize_name("带控制\x01字符") == "带控制_字符"
    assert sanitize_name(" 名称.  ") == "名称"
    assert sanitize_name(" . ", fallback="替代") == "替代"
    assert sanitize_name("CON") == "CON_"
    assert sanitize_name("con.txt") == "con_.txt"
    assert len(sanitize_name("x" * 80)) == 60


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("底座.STEP", "设计与模型"),
        ("raw_0312.csv", "实验与数据"),
        ("周报.pptx", "汇报与会议"),
        ("设备手册.pdf", "参考资料"),
        ("方案评审.docx", "需求与方案"),
        ("评审会议纪要.docx", "需求与方案"),
        ("random.zip", "其他"),
    ],
)
def test_suggest_category_prefers_keywords_then_extensions(filename, expected):
    assert suggest_category(filename) == expected


def test_category_mapping_and_folder_names():
    assert category_of("实验数据") == "实验与数据"
    assert category_of("图片截图") == "实验与数据"
    assert category_of("汇报PPT") == "汇报与会议"
    assert category_of("会议纪要") == "汇报与会议"
    assert category_of("交付版本") == "交付与成果"
    assert category_of("参考资料") == "参考资料"
    assert category_of("未知类型") == "其他"
    assert category_folder("实验与数据") == "03_实验与数据"
    assert category_folder("实验数据") == "03_实验与数据"
    assert len(ARCHIVE_CATEGORIES) == 7


def test_ensure_project_tree_creates_all_categories_and_deduplicates_project_names(tmp_path):
    first = Project(id="p1", name="相同项目")
    second = Project(id="p2", name="相同项目")
    workspace = make_workspace(tmp_path, first, second)

    first_dir = ensure_project_tree(workspace, first)
    second_dir = ensure_project_tree(workspace, second)

    assert first.archiveFolder == "相同项目"
    assert second.archiveFolder == "相同项目_2"
    assert first_dir.is_dir()
    assert second_dir.is_dir()
    assert {path.name for path in first_dir.iterdir()} == {
        category_folder(category) for _code, category in ARCHIVE_CATEGORIES
    }


def test_project_dir_reuses_unowned_directory_and_requires_root(tmp_path):
    project = Project(id="p1", name="已有目录")
    unowned = tmp_path / "已有目录"
    unowned.mkdir()
    workspace = make_workspace(tmp_path, project)

    assert project_dir(workspace, project) == unowned
    assert project.archiveFolder == "已有目录"

    with pytest.raises(ValueError, match="请先设置归档根目录。"):
        project_dir(Workspace(projects=[Project(name="无根目录")]), Project(name="无根目录"))


def test_project_dir_sanitizes_imported_folder_values_to_keep_paths_under_root(tmp_path):
    project = Project(id="p1", name="项目", archiveFolder="../outside")
    workspace = make_workspace(tmp_path / "root", project)

    folder = project_dir(workspace, project)

    assert folder.resolve().is_relative_to(Path(workspace.archiveRoot).resolve())
    assert "/" not in project.archiveFolder
    assert "\\" not in project.archiveFolder


def test_archive_file_copies_with_and_without_task_and_avoids_duplicate_date_prefix(tmp_path):
    project = Project(id="p1", name="项目")
    workspace = make_workspace(tmp_path / "root", project)
    source = tmp_path / "data.csv"
    source.write_text("a,b\n1,2\n", encoding="utf-8")
    dated_source = tmp_path / "2025-03-04_report.csv"
    dated_source.write_text("report", encoding="utf-8")
    task = Task(id="t1", title="任务/甲")

    with_task = archive_file(workspace, project, source, "实验与数据", task=task, on_date="2025-03-04")
    without_task = archive_file(workspace, project, source, "实验数据", on_date="2025-03-04")
    already_dated = archive_file(workspace, project, dated_source, "实验与数据", on_date="2025-03-04")

    assert with_task.name == "2025-03-04_任务_甲_data.csv"
    assert without_task.name == "2025-03-04_data.csv"
    assert already_dated.name == "2025-03-04_report.csv"
    assert with_task.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert source.exists()


def test_archive_file_adds_collision_suffix_and_moves_source(tmp_path):
    project = Project(id="p1", name="项目")
    workspace = make_workspace(tmp_path / "root", project)
    first_source = tmp_path / "first" / "same.txt"
    second_source = tmp_path / "second" / "same.txt"
    first_source.parent.mkdir()
    second_source.parent.mkdir()
    first_source.write_text("first", encoding="utf-8")
    second_source.write_text("second", encoding="utf-8")
    task = Task(id="t1", title="任务")

    first = archive_file(workspace, project, first_source, "其他", task=task, on_date="2025-03-04")
    second = archive_file(workspace, project, second_source, "其他", task=task, on_date="2025-03-04")

    assert first.name == "2025-03-04_任务_same.txt"
    assert second.name == "2025-03-04_任务_same (2).txt"

    move_source = tmp_path / "move.txt"
    move_source.write_text("move", encoding="utf-8")
    moved = archive_file(workspace, project, move_source, "其他", move=True, on_date="2025-03-04")
    assert moved.name == "2025-03-04_move.txt"
    assert not move_source.exists()
    assert moved.read_text(encoding="utf-8") == "move"


def test_archive_file_returns_source_already_inside_category_directory(tmp_path):
    project = Project(id="p1", name="项目")
    workspace = make_workspace(tmp_path / "root", project)
    category_dir = ensure_project_tree(workspace, project) / category_folder("实验与数据")
    source = category_dir / "already.csv"
    source.write_text("same", encoding="utf-8")

    result = archive_file(workspace, project, source, "实验与数据", on_date="2025-03-04")

    assert result == source
    assert list(category_dir.iterdir()) == [source]


def test_archive_file_copies_and_moves_directories(tmp_path):
    project = Project(id="p1", name="项目")
    workspace = make_workspace(tmp_path / "root", project)
    source = tmp_path / "docs.v1"
    source.mkdir()
    (source / "readme.txt").write_text("docs", encoding="utf-8")

    copied = archive_file(workspace, project, source, "参考资料", on_date="2025-03-04")
    assert copied.name == "2025-03-04_docs.v1"
    assert (copied / "readme.txt").read_text(encoding="utf-8") == "docs"

    move_source = tmp_path / "move-folder"
    move_source.mkdir()
    (move_source / "data.txt").write_text("move", encoding="utf-8")
    moved = archive_file(workspace, project, move_source, "参考资料", move=True, on_date="2025-03-04")
    assert moved.name == "2025-03-04_move-folder"
    assert not move_source.exists()
    assert (moved / "data.txt").read_text(encoding="utf-8") == "move"


def test_rename_project_folder_rewrites_archive_and_task_paths_only_inside_old_folder(tmp_path):
    project = Project(id="p1", name="旧项目")
    workspace = make_workspace(tmp_path / "root", project)
    old_dir = ensure_project_tree(workspace, project)
    archived_file = old_dir / category_folder("其他") / "file.txt"
    external_file = workspace.archiveRoot and (tmp_path / "unrelated" / "file.txt")
    project.archives = [
        ArchiveItem(id="a1", path=str(archived_file)),
        ArchiveItem(id="a2", path=str(external_file)),
    ]
    project.tasks = [
        Task(id="t1", archivePath=str(old_dir / "task.txt")),
        Task(id="t2", archivePath=str(tmp_path / "unrelated" / "task.txt")),
    ]

    assert rename_project_folder(workspace, project, "新/项目")

    new_dir = Path(workspace.archiveRoot) / "新_项目"
    assert project.archiveFolder == "新_项目"
    assert not old_dir.exists()
    assert project.archives[0].path == str(new_dir / category_folder("其他") / "file.txt")
    assert project.archives[1].path == str(external_file)
    assert project.tasks[0].archivePath == str(new_dir / "task.txt")
    assert project.tasks[1].archivePath == str(tmp_path / "unrelated" / "task.txt")


def test_rename_project_folder_failure_does_not_change_model_or_paths(tmp_path, monkeypatch):
    project = Project(id="p1", name="旧项目")
    workspace = make_workspace(tmp_path / "root", project)
    old_dir = ensure_project_tree(workspace, project)
    archive = ArchiveItem(id="a1", path=str(old_dir / "file.txt"))
    project.archives.append(archive)
    old_folder = project.archiveFolder
    old_path = archive.path

    def fail_rename(*_args):
        raise OSError("busy")

    monkeypatch.setattr(archive_fs.os, "rename", fail_rename)

    assert not rename_project_folder(workspace, project, "新项目")
    assert project.archiveFolder == old_folder
    assert archive.path == old_path
    assert old_dir.is_dir()


def test_missing_project_folder_is_reassigned_lazily(tmp_path):
    project = Project(id="p1", name="新名称", archiveFolder="旧名称")
    workspace = make_workspace(tmp_path / "root", project)

    assert rename_project_folder(workspace, project, "新名称")
    assert project.archiveFolder == ""
    assert project_dir(workspace, project).name == "新名称"


def test_import_normalization_preserves_new_and_legacy_archive_types_and_folder_fields(tmp_path):
    raw = {
        "archiveRoot": str(tmp_path / "archive"),
        "projects": [
            {
                "id": "p1",
                "name": "项目",
                "archiveFolder": "项目文件夹",
                "archives": [
                    {"id": "new", "type": "实验与数据"},
                    {"id": "legacy", "type": "实验数据"},
                    {"id": "unknown", "type": "历史自定义类型"},
                ],
            }
        ],
    }

    workspace, _ = normalize_workspace(raw)

    assert workspace.archiveRoot == str(tmp_path / "archive")
    assert workspace.projects[0].archiveFolder == "项目文件夹"
    assert [item.type for item in workspace.projects[0].archives] == [
        "实验与数据",
        "实验数据",
        "历史自定义类型",
    ]


def test_storage_roundtrip_keeps_archive_fields_and_types(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    workspace = Workspace(
        archiveRoot=str(tmp_path / "archive"),
        projects=[
            Project(
                id="p1",
                name="项目",
                archiveFolder="项目文件夹",
                archives=[
                    ArchiveItem(id="new", type="需求与方案"),
                    ArchiveItem(id="legacy", type="实验数据"),
                    ArchiveItem(id="unknown", type="历史自定义类型"),
                ],
            )
        ],
    )

    save_workspace(workspace)
    loaded = load_workspace()

    assert loaded.archiveRoot == workspace.archiveRoot
    assert loaded.projects[0].archiveFolder == "项目文件夹"
    assert [item.type for item in loaded.projects[0].archives] == [
        "需求与方案",
        "实验数据",
        "历史自定义类型",
    ]
    payload = json.loads((tmp_path / "ProjectDeskLocal" / "workspace.json").read_text(encoding="utf-8"))
    assert payload["workspace"]["archiveRoot"] == workspace.archiveRoot


def test_merge_workspace_clears_archive_folder_collisions_and_keeps_local_root():
    target = Workspace(
        archiveRoot="C:/local/archive",
        projects=[Project(id="existing", name="已有", archiveFolder="Shared")],
    )
    incoming = Workspace(
        archiveRoot=r"\\evil\share",
        selectedProjectId="incoming-1",
        projects=[
            Project(id="incoming-1", name="冲突项目", archiveFolder="shared"),
            Project(id="incoming-2", name="新项目", archiveFolder="NewFolder"),
            Project(id="incoming-3", name="重复新项目", archiveFolder="newfolder"),
        ],
    )

    merge_workspace(target, incoming)

    assert target.archiveRoot == "C:/local/archive"
    assert [project.archiveFolder for project in target.projects] == [
        "Shared",
        "",
        "NewFolder",
        "",
    ]


def test_relink_paths_updates_archive_and_task_references_across_projects(tmp_path):
    old_path = tmp_path / "old" / "file.txt"
    new_path = tmp_path / "new" / "file.txt"
    outside_path = tmp_path / "outside.txt"
    first_archive = ArchiveItem(id="archive-1", path=str(old_path))
    first_task = Task(id="task-1", archivePath=str(old_path))
    second_archive = ArchiveItem(id="archive-2", path=str(old_path))
    second_task = Task(id="task-2", archivePath=str(outside_path))
    workspace = Workspace(
        projects=[
            Project(
                id="project-1",
                name="项目一",
                archives=[first_archive],
                tasks=[first_task],
            ),
            Project(
                id="project-2",
                name="项目二",
                archives=[second_archive],
                tasks=[second_task],
            ),
        ],
    )

    relink_paths(workspace, old_path, new_path)

    assert first_archive.path == str(new_path)
    assert first_task.archivePath == str(new_path)
    assert second_archive.path == str(new_path)
    assert second_task.archivePath == str(outside_path)

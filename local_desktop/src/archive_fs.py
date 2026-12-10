from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from .models import today

if TYPE_CHECKING:
    from .models import Project, Task, Workspace


ARCHIVE_CATEGORIES = [
    ("01", "需求与方案"),
    ("02", "设计与模型"),
    ("03", "实验与数据"),
    ("04", "汇报与会议"),
    ("05", "交付与成果"),
    ("06", "参考资料"),
    ("99", "其他"),
]

LEGACY_TYPE_MAP = {
    "实验数据": "实验与数据",
    "图片截图": "实验与数据",
    "汇报PPT": "汇报与会议",
    "会议纪要": "汇报与会议",
    "交付版本": "交付与成果",
    "其他": "其他",
}

_CATEGORY_CODES = {name: code for code, name in ARCHIVE_CATEGORIES}
_INVALID_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{number}"
    for prefix in ("COM", "LPT")
    for number in range(1, 10)
}


def _safe_folder_name(name: str) -> bool:
    return (
        bool(name)
        and name not in {".", ".."}
        and "/" not in name
        and "\\" not in name
        and not Path(name).is_absolute()
        and sanitize_name(name) == name
    )


def category_of(type_: str) -> str:
    if type_ in _CATEGORY_CODES:
        return type_
    return LEGACY_TYPE_MAP.get(type_, "其他")


def category_folder(category: str) -> str:
    category_name = category_of(category)
    return f"{_CATEGORY_CODES[category_name]}_{category_name}"


def sanitize_name(name: str, fallback: str = "未命名") -> str:
    cleaned = _INVALID_NAME_CHARS.sub("_", str(name)).strip().rstrip(". ").strip()
    if not cleaned:
        cleaned = _INVALID_NAME_CHARS.sub("_", str(fallback)).strip().rstrip(". ").strip()
    cleaned = cleaned[:60].rstrip(". ").strip()
    if not cleaned:
        cleaned = "未命名"
    base, separator, suffix = cleaned.partition(".")
    if base.upper() in _RESERVED_NAMES:
        cleaned = f"{base}_{separator}{suffix}" if separator else f"{base}_"
    return cleaned[:60].rstrip(". ").strip() or "未命名"


def suggest_category(filename: str) -> str:
    normalized = str(filename).replace("\\", "/")
    path = Path(normalized)
    stem = path.stem.casefold()
    keyword_rules = [
        (("需求", "方案", "评审", "requirement", "spec"), "需求与方案"),
        (("交付", "final", "发布", "正式", "专利", "论文", "release"), "交付与成果"),
        (("手册", "manual", "datasheet", "规格书", "文献", "参考"), "参考资料"),
        (("会议", "纪要", "汇报", "周报", "meeting"), "汇报与会议"),
        (("实验", "测试", "数据", "test", "raw"), "实验与数据"),
        (("模型", "图纸", "model", "cad"), "设计与模型"),
    ]
    for keywords, category in keyword_rules:
        if any(keyword.casefold() in stem for keyword in keywords):
            return category

    extension = path.suffix.casefold()
    model_extensions = {
        ".step", ".stp", ".igs", ".iges", ".sldprt", ".sldasm", ".slddrw",
        ".dwg", ".dxf", ".x_t", ".x_b", ".stl", ".prt", ".asm", ".catpart",
        ".catproduct", ".3dm", ".f3d", ".obj",
    }
    data_extensions = {
        ".csv", ".xlsx", ".xls", ".mat", ".dat", ".log", ".h5", ".hdf5",
        ".tdms", ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff",
    }
    report_extensions = {".ppt", ".pptx", ".key"}
    if extension in model_extensions:
        return "设计与模型"
    if extension in data_extensions:
        return "实验与数据"
    if extension in report_extensions:
        return "汇报与会议"
    return "其他"


def _unique_project_folder(workspace: Workspace, project: Project, name: str) -> str:
    base = sanitize_name(name, "未命名项目")
    used = {
        item.archiveFolder.casefold()
        for item in workspace.projects
        if item is not project and item.archiveFolder
    }
    candidate = base
    index = 2
    while candidate.casefold() in used:
        suffix = f"_{index}"
        candidate = f"{base[:60 - len(suffix)].rstrip('. ')}{suffix}"
        index += 1
    return candidate


def project_dir(workspace: Workspace, project: Project, create: bool = False) -> Path:
    root_value = str(workspace.archiveRoot or "").strip()
    if not root_value:
        raise ValueError("请先设置归档根目录。")
    if not project.archiveFolder:
        project.archiveFolder = _unique_project_folder(workspace, project, project.name)
    elif not _safe_folder_name(project.archiveFolder):
        project.archiveFolder = _unique_project_folder(
            workspace,
            project,
            sanitize_name(project.archiveFolder, "未命名项目"),
        )
    root = Path(root_value)
    path = root / project.archiveFolder
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("项目归档文件夹必须位于归档根目录内。") from exc
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_project_tree(workspace: Workspace, project: Project) -> Path:
    folder = project_dir(workspace, project, create=True)
    for _code, category in ARCHIVE_CATEGORIES:
        (folder / category_folder(category)).mkdir(parents=True, exist_ok=True)
    return folder


def _inside(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def _unique_destination(directory: Path, filename: str, is_directory: bool) -> Path:
    destination = directory / filename
    if not destination.exists():
        return destination
    if is_directory:
        stem, suffix = filename, ""
    else:
        path = Path(filename)
        stem, suffix = path.stem, path.suffix
    index = 2
    while True:
        candidate_name = f"{stem} ({index}){suffix}"
        destination = directory / candidate_name
        if not destination.exists():
            return destination
        index += 1


def archive_file(
    workspace: Workspace,
    project: Project,
    src: Path,
    category: str,
    task: Task | None = None,
    move: bool = False,
    on_date: str | None = None,
) -> Path:
    source = Path(src)
    directory = project_dir(workspace, project, create=True) / category_folder(category)
    directory.mkdir(parents=True, exist_ok=True)
    if source.exists() and _inside(source, directory):
        return source
    if source.is_dir() and _inside(directory, source):
        raise ValueError("不能将归档根目录或其父目录归档到自身内部。")

    date_prefix = f"{on_date or today()}_"
    is_directory = source.is_dir()
    source_stem = source.name if is_directory else source.stem
    source_suffix = "" if is_directory else source.suffix
    if source_stem.startswith(date_prefix):
        source_stem = source_stem[len(date_prefix):]
    source_stem = sanitize_name(source_stem)
    if task:
        filename = f"{date_prefix}{sanitize_name(task.title)}_{source_stem}"
    else:
        filename = f"{date_prefix}{source_stem}"
    suffix = _INVALID_NAME_CHARS.sub("_", source_suffix)
    if suffix and not suffix.startswith("."):
        suffix = f".{suffix}"
    destination = _unique_destination(directory, f"{filename}{suffix}", is_directory)
    if move:
        shutil.move(str(source), str(destination))
    elif is_directory:
        shutil.copytree(source, destination)
    else:
        shutil.copy2(source, destination)
    return destination


def _rewritten_path(value: str, old_dir: Path, new_dir: Path) -> str:
    if not value:
        return value
    old_path = os.path.abspath(str(old_dir))
    current_path = os.path.abspath(value)
    normalized_old = os.path.normcase(old_path)
    normalized_current = os.path.normcase(current_path)
    try:
        if os.path.commonpath([normalized_old, normalized_current]) != normalized_old:
            return value
    except ValueError:
        return value
    relative = os.path.relpath(current_path, old_path)
    return str(new_dir / relative)


def relink_paths(workspace: Workspace, old: Path, new: Path) -> None:
    old_path = Path(old)
    new_path = Path(new)
    for project in workspace.projects:
        for archive in project.archives:
            archive.path = _rewritten_path(archive.path, old_path, new_path)
        for task in project.tasks:
            task.archivePath = _rewritten_path(task.archivePath, old_path, new_path)


def rename_project_folder(workspace: Workspace, project: Project, new_name: str) -> bool:
    if not project.archiveFolder:
        return True
    if not _safe_folder_name(project.archiveFolder):
        project.archiveFolder = ""
        return True
    root_value = str(workspace.archiveRoot or "").strip()
    if not root_value:
        project.archiveFolder = ""
        return True
    old_dir = Path(root_value) / project.archiveFolder
    if not old_dir.exists():
        project.archiveFolder = ""
        return True

    new_folder = _unique_project_folder(workspace, project, new_name)
    if new_folder == project.archiveFolder:
        return True
    new_dir = Path(root_value) / new_folder
    if new_dir.exists():
        return False
    try:
        os.rename(old_dir, new_dir)
    except OSError:
        return False

    project.archiveFolder = new_folder
    for archive in project.archives:
        archive.path = _rewritten_path(archive.path, old_dir, new_dir)
    for task in project.tasks:
        task.archivePath = _rewritten_path(task.archivePath, old_dir, new_dir)
    return True

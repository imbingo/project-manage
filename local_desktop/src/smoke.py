"""Isolated packaged startup/export checks; never loads the user's workspace."""
import os
from pathlib import Path
import tempfile

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .models import Project, Task, Workspace, ProgressEntry, DailyLog, today
from .metrics import add_days


def run() -> int:
    from . import app as ui
    from .import_export import export_weekly_report_excel, export_project_briefing_ppt, week_bounds

    with tempfile.TemporaryDirectory(prefix="project-manage-smoke-") as temporary:
        os.environ["APPDATA"] = temporary
        output = Path(os.environ.get("PROJECT_MANAGE_SMOKE_DIR", temporary))
        output.mkdir(parents=True, exist_ok=True)
        application = QApplication.instance() or QApplication([])
        application.setFont(QFont("Microsoft YaHei UI", 10))
        application.setStyleSheet(ui.app_stylesheet())
        tasks = [Task(id=f"task-{i}", title=f"量测设备验证阶段 {i + 1}：重复性与稳定性测试及结果复核", responsible="工程负责人", startDate=add_days(today(), i - 6), duration=9, risk=["H", "M", "L"][i % 3], status="Ongoing", note="记录验证条件、问题原因及复测结论。", progressEntries=[ProgressEntry(today(), 60, 40)]) for i in range(18)]
        project = Project(id="demo", name="量测设备导入与验证", summary="本周完成重复性验证，待复测结果确认后进入下一阶段。", topRisk="关键设备复测结果尚未确认，需要跟踪偏差原因。", nextStep="完成复测、更新报告并召开评审。", deadline=add_days(today(), 25), tasks=tasks, dailyLogs=[DailyLog(taskId=tasks[0].id, date=today(), responsible="工程负责人", actualText="完成首轮实验", result="延期", delayReason="等待复测")])
        workspace = Workspace(projects=[project], selectedProjectId="demo", selectedDate=add_days(today(), -30))
        ui.load_workspace = lambda: workspace
        window = ui.MainWindow()
        window.show()
        for width, height in [(1366, 768), (1600, 900), (1920, 1080)]:
            window.resize(width, height)
            application.processEvents()
            window.refresh_today()
            application.processEvents()
            assert window.plan.viewport().height() >= 300
            window.grab().save(str(output / f"tasks-{width}.png"))
        window.resize(1366, 768)
        window.brief_toggle.setChecked(True)
        window.detail_toggle.setChecked(True)
        window.select_task_by_id(tasks[0].id)
        application.processEvents()
        window.grab().save(str(output / "expanded-1366.png"))
        window.navigate_to("总览")
        application.processEvents()
        window.grab().save(str(output / "overview-1366.png"))
        start, end = week_bounds(today())
        export_weekly_report_excel(project, start, end, output / "weekly.xlsx")
        export_project_briefing_ppt(project, start, end, output / "briefing.pptx")
        assert not window.windowIcon().isNull()
        window.close()
        application.processEvents()
        (output / "success.txt").write_text("Startup, widgets and exports passed.", encoding="utf-8")
    return 0

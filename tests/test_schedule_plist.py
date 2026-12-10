"""第 5 輪 F：解析 launchd plist 並檢查所有設定條目。"""

import plistlib


def test_f_render_plist_contains_all_required_launchd_settings(tmp_path):
    """依據：規格第 5 輪 F（全部條目，未編號）；手算：30×60=1800 秒；命令 3 段，stdout/stderr 同 logs/update.log。"""
    from cli.schedule_plist import render_plist

    project_dir = tmp_path / "AI 每日日報"
    python = project_dir / ".venv" / "bin" / "python"

    rendered = render_plist(project_dir, python)

    assert isinstance(rendered, bytes)
    data = plistlib.loads(rendered)
    assert data["Label"] == "com.aidaily.update"
    assert data["ProgramArguments"] == [str(python), "-m", "cli.update"]
    assert data["WorkingDirectory"] == str(project_dir)
    assert data["StartInterval"] == 1800
    assert data["RunAtLoad"] is True
    assert data["StandardOutPath"] == str(project_dir / "logs" / "update.log")
    assert data["StandardErrorPath"] == str(project_dir / "logs" / "update.log")
    search_path = data["EnvironmentVariables"]["PATH"]
    assert search_path.startswith("/opt/homebrew/bin:")
    assert "/usr/bin" in search_path.split(":")

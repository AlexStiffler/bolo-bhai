from config.settings import Settings
from storage.activity import Activity
from ui.widgets import SettingsDialog


def test_activity_privacy_and_separate_totals(tmp_path):
    path = tmp_path / "activity.sqlite3"
    activity = Activity(path)
    activity.record("private words", history=False, totals=False)
    assert not path.exists()
    assert (activity.session_count, activity.session_words) == (1, 2)
    activity.record("counts only", history=False, totals=True)
    assert Activity(path).history() == []
    assert Activity(path).totals() == (1, 2)
    activity.record("save this transcript", history=True, totals=False)
    assert Activity(path).history()[0][1] == "save this transcript"
    activity.clear_history()
    assert Activity(path).history() == []
    assert Activity(path).totals() == (1, 2)


def test_dashboard_saves_profiles_and_privacy(app, tmp_path):
    settings = Settings(app_modes={"notepad.exe": "Technical"})
    dialog = SettingsDialog(
        settings, "Ready", Activity(tmp_path / "activity.sqlite3"), False, "notepad.exe"
    )
    assert dialog.tabs.count() == 5
    assert not dialog.startup.isChecked()
    assert not dialog.history.enabled.isChecked()
    dialog.app_profiles.add_row("Chrome.EXE", "Casual")
    dialog.history.enabled.setChecked(True)
    result = dialog.result_settings()
    assert result.app_modes == {"notepad.exe": "Technical", "chrome.exe": "Casual"}
    assert result.save_history and not result.save_totals
    state = tmp_path / "settings.json"
    result.save(state)
    assert Settings.load(state) == result
    dialog.close()

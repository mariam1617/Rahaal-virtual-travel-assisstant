from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.history import ui as history_ui


class _HistoryService:
    def list_history(self, _user_id):
        return [{
            "history_id": "history-1",
            "title": "Cairo trip",
            "status": "approved",
            "start_date": "2026-01-01",
        }]

    def get_history(self, _user_id, _history_id):
        return {
            "start_date": "2026-01-01",
            "places": [{
                "day_number": 1,
                "activity_idx": 0,
                "name": "Museum",
                "category": None,
                "ratable": True,
                "reason": "ok",
                "rated": False,
                "rating": None,
            }],
        }

    def list_suggestions(self, _user_id):
        return []


def test_history_toggle_renders_plan_with_missing_category(monkeypatch):
    monkeypatch.setattr(
        history_ui, "get_default_service", lambda: _HistoryService()
    )
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path))
    app.session_state["auth_user"] = {
        "user_id": "history-test-user",
        "name": "History Tester",
        "token": "",
    }

    app.run()
    assert app.session_state["show_history"] is False
    next(button for button in app.button if button.key == "nav_history").click().run()

    assert app.session_state["show_history"] is True
    assert not app.exception
    assert any(header.value == "My trip history" for header in app.header)
    assert any("Museum" in expander.label for expander in app.expander)

    next(button for button in app.button if button.key == "nav_history").click().run()

    assert app.session_state["show_history"] is False
    assert not app.exception

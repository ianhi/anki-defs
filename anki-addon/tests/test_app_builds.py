"""The add-on's route registration must import and build without Anki."""


def test_addon_app_builds_with_expected_routes():
    from anki_defs.handlers import register_routes
    from anki_defs.server.app import app

    register_routes()
    paths = {r.rule for r in app.routes}
    assert {
        "/api/ai/circuit",
        "/api/auth/token",
        "/api/anki/comprehensibility",
        "/api/reader/story",
    } <= paths
    assert any(p.startswith("/api/pdf/") for p in paths)
    assert any(p.startswith("/api/translate") for p in paths)

from fermi_ifbeam.config import DEFAULT_URLS, load_settings


def test_defaults(tmp_path):
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n")
    s = load_settings(config_file=str(cfg), use_env_file=False, environ={})
    assert s.urls == DEFAULT_URLS
    assert s.naive_tz == "America/Chicago"
    assert s.sources == {}


def test_priority_order(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("server:\n  timeout: 11\n  retries: 5\ntime:\n  output_tz: local\n"
                   "cache:\n  enabled: true\n")
    envf = tmp_path / ".env"
    envf.write_text("IFBEAM_TIMEOUT=22\nexport IFBEAM_RETRIES='6'\n# comment\n")
    environ = {"IFBEAM_TIMEOUT": "33"}
    s = load_settings({"timeout": None}, config_file=str(cfg), env_file=str(envf), environ=environ)
    assert s.timeout == 33.0 and s.sources["timeout"] == "env:IFBEAM_TIMEOUT"
    assert s.retries == 6 and s.sources["retries"].startswith("envfile:")
    assert s.tz == "local" and s.sources["tz"].startswith("config:")
    assert s.cache_enabled is True
    s = load_settings({"timeout": 44}, config_file=str(cfg), env_file=str(envf), environ=environ)
    assert s.timeout == 44.0 and s.sources["timeout"] == "override"


def test_env_aliases_and_lists(tmp_path):
    cfg = tmp_path / "e.yaml"
    cfg.write_text("{}\n")
    s = load_settings(config_file=str(cfg), use_env_file=False,
                      environ={"FERMI_SSO_COOKIE_FILE": "/x", "IFBEAM_URLS": "https://a, https://b",
                               "IFBEAM_CACHE": "yes"})
    assert s.sso_cookie_file == "/x"
    assert s.urls == ["https://a", "https://b"]
    assert s.cache_enabled is True
    s = load_settings(config_file=str(cfg), use_env_file=False,
                      environ={"FERMI_SSO_COOKIE_FILE": "/x", "IFBEAM_SSO_COOKIE_FILE": "/y"})
    assert s.sso_cookie_file == "/y"


def test_unknown_override(tmp_path):
    import pytest
    cfg = tmp_path / "e.yaml"
    cfg.write_text("{}\n")
    with pytest.raises(KeyError):
        load_settings({"nope": 1}, config_file=str(cfg), use_env_file=False, environ={})


def test_repo_config_parses():
    from pathlib import Path
    cfg = Path(__file__).resolve().parents[1] / "config" / "ifbeam.yaml"
    s = load_settings(config_file=str(cfg), use_env_file=False, environ={})
    assert s.urls[0].startswith("https://ifb-data")
    assert s.status_urls[0].startswith("https://dbdata3vm")
    assert s.snapshot_lag_seconds == 120

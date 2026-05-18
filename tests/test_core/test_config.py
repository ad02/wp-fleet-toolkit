import json
import os
import pytest
from pathlib import Path
from core.config import ToolkitConfig


@pytest.fixture
def config_dir(tmp_path):
    sites = {
        "sites": [
            {"domain": "test.com", "wpe_account": "account-1", "wpe_install": "test", "active": True},
            {"domain": "inactive.com", "wpe_account": "account-1", "wpe_install": "inactive", "active": False},
        ]
    }
    accounts = {
        "wpengine": {
            "account-1": {"id": "acc1", "label": "Account 1", "site_count": 2}
        }
    }
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "sites.json").write_text(json.dumps(sites))
    (data_dir / "accounts.json").write_text(json.dumps(accounts))
    return tmp_path


def test_load_sites(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    sites = cfg.get_active_sites()
    assert len(sites) == 1
    assert sites[0]["domain"] == "test.com"


def test_get_site_by_domain(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    site = cfg.get_site("test.com")
    assert site is not None
    assert site["wpe_install"] == "test"


def test_get_site_not_found(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    assert cfg.get_site("nope.com") is None


def test_get_account(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    acc = cfg.get_account("account-1")
    assert acc["label"] == "Account 1"


def test_get_sites_by_account(config_dir):
    cfg = ToolkitConfig(root_dir=config_dir)
    sites = cfg.get_sites_by_account("account-1")
    assert len(sites) == 1
    assert sites[0]["domain"] == "test.com"


def test_env_var_access(config_dir):
    os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test"
    cfg = ToolkitConfig(root_dir=config_dir)
    assert cfg.get_env("ANTHROPIC_API_KEY") == "sk-ant-test"
    assert cfg.get_env("NONEXISTENT", "default") == "default"

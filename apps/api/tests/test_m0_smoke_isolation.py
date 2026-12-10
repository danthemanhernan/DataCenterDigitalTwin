"""Guard against resolved Compose names bypassing the test project namespace."""

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[3] / "scripts/m0/compose_smoke.py"
spec = importlib.util.spec_from_file_location("m0_smoke", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_resolved_default_resources_are_renamed_before_use():
    config = {
        "name": "normal-project",
        "volumes": {"data": {"name": "normal-project_data"}},
        "networks": {"default": {"name": "normal-project_default"}},
        "services": {
            "api": {
                "container_name": "normal-api",
                "image": "mini-dc-app:latest",
                "ports": [{"target": 8000, "published": "8000"}],
            }
        },
    }
    result = module.isolate_config(config, "dc-m0-test")
    assert result["name"] == "dc-m0-test"
    assert result["volumes"]["data"]["name"] == "dc-m0-test_data"
    assert result["networks"]["default"]["name"] == "dc-m0-test_default"
    assert "container_name" not in result["services"]["api"]
    assert result["services"]["api"]["ports"][0]["host_ip"] == "127.0.0.1"
    assert result["services"]["api"]["ports"][0]["published"] == "0"


def test_external_volume_is_rejected():
    with pytest.raises(ValueError, match="External"):
        module.isolate_config({"volumes": {"data": {"external": True}}, "services": {}}, "dc-m0-test")


def test_go_and_python_build_images_remain_distinct():
    config = {
        "services": {
            "api": {"image": "mini-dc-app:latest"},
            "ingest": {"image": "mini-dc-go-ingest:latest"},
            "simulator": {"image": "mini-dc-go-simulator:latest"},
            "frontend": {"image": "mini-dc-frontend:latest"},
        }
    }
    isolated = module.isolate_config(config, "dc-m0-test")
    assert isolated["services"]["api"]["image"] == "dc-m0-test-app"
    assert isolated["services"]["ingest"]["image"] == "dc-m0-test-go"
    assert isolated["services"]["simulator"]["image"] == "dc-m0-test-go-simulator"
    assert isolated["services"]["frontend"]["image"] == "dc-m0-test-frontend"

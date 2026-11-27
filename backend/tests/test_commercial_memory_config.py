from datetime import UTC, datetime, timedelta
import json
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.models.commercial_memory_entities import CommercialMemoryReceipt
from app.services.commercial_memory_config import MemoryConfigurationError, load_memory_runtime
from app.services.commercial_memory_transport import MemoryBindingSettings


def private_json(tmp_path, data, name="memory-server.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)
    return path


def binding():
    return {"provider": "memmy", "binding_key": "server-personal", "space_id": str(uuid4()),
            "owner_user_id": str(uuid4()), "enabled": True, "base_url": "http://127.0.0.1:18960",
            "token": "EXAMPLE-SYNTHETIC-NOT-A-REAL-CREDENTIAL"}


def test_empty_path_is_local_only_and_explicit_config_loading_never_connects(tmp_path, monkeypatch):
    import app.services.commercial_memory_bridge as bridge
    def must_not_construct_transport(*args):
        raise AssertionError("Configuration load must not even construct a transport")
    monkeypatch.setattr(bridge, "provider_from_settings", must_not_construct_transport)
    guard = lambda *args: False
    runtime = load_memory_runtime("", source_guard=guard)
    assert runtime.bindings == () and runtime.source_guard is guard
    opportunity, project = uuid4(), uuid4()
    path = private_json(tmp_path, {"version": 1, "bindings": [binding()], "opportunity_projects": {str(opportunity): str(project)}})
    runtime = load_memory_runtime(path, source_guard=guard)
    assert len(runtime.bindings) == 1 and runtime.opportunity_projects == ((opportunity, project),)
    assert isinstance(runtime.bindings[0].token, SecretStr)
    assert "SYNTHETIC-SECRET" not in repr(runtime)


def test_private_permissions_personal_cli_and_validation_errors_never_echo_secret(tmp_path):
    value = binding()
    path = private_json(tmp_path, {"bindings": [value]})
    path.chmod(0o644)
    with pytest.raises(MemoryConfigurationError, match="private_file_permissions"):
        load_memory_runtime(path)
    path.chmod(0o600)
    value["owner_user_id"] = "not-a-uuid"
    path = private_json(tmp_path, {"bindings": [value]})
    with pytest.raises(MemoryConfigurationError) as error:
        load_memory_runtime(path)
    assert str(error.value) == "invalid_memory_server_configuration"
    assert "SYNTHETIC-SECRET" not in str(error.value)
    personal = tmp_path / ".memmy"
    personal.mkdir()
    forbidden = private_json(personal, {"bindings": []})
    with pytest.raises(MemoryConfigurationError, match="personal_cli"):
        load_memory_runtime(forbidden)


def test_binding_identity_changes_with_endpoint_not_secret_rotation_and_duplicates_reject(tmp_path):
    config = MemoryBindingSettings.model_validate(binding())
    assert config.effective_binding_key == config.model_copy(update={"token": SecretStr("rotated")}).effective_binding_key
    assert config.effective_binding_key != config.model_copy(update={"base_url": "http://127.0.0.1:18961"}).effective_binding_key
    raw = binding()
    path = private_json(tmp_path, {"bindings": [raw, raw]})
    with pytest.raises(MemoryConfigurationError):
        load_memory_runtime(path)
    path.write_text('{"version": 1, "version": 1}', encoding="utf-8")
    with pytest.raises(MemoryConfigurationError, match="duplicate"):
        load_memory_runtime(path)


def test_reconciliation_only_accepts_server_pinned_exact_operation_proof(tmp_path):
    memory_id = uuid4()
    grant = {"memory_id": str(memory_id), "binding_key": "binding:fingerprint", "operation_key": "op:one",
        "proof_ref": "admin-verified-remote-log", "remote_ids": ["remote-1"], "confirmed_absent": False,
        "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    runtime = load_memory_runtime(private_json(tmp_path, {"reconciliation_grants": [grant]}))
    receipt = CommercialMemoryReceipt(memory_id=memory_id, binding_key="binding:fingerprint", operation_key="op:one")
    verify = runtime.reconciliation_guard
    assert verify(None, None, None, receipt, "admin-verified-remote-log", ["remote-1"], False)
    assert not verify(None, None, None, receipt, "admin-verified-remote-log", ["another-customer-id"], False)
    assert not verify(None, None, None, receipt, "operator-says-so", ["remote-1"], False)
    receipt.operation_key = "op:another"
    assert not verify(None, None, None, receipt, "admin-verified-remote-log", ["remote-1"], False)

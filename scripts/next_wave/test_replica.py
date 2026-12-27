"""Scope isolation, replay consistency and scratch process loss."""

import sqlite3

import pytest
import replica as sim


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "sim.sqlite"
    sim.init(path)
    with sim.connection(path) as db:
        yield db


def write(
    db,
    actor="user-one",
    tenant="one",
    key="same",
    body="first",
    owner="initial",
    generation=1,
):
    return sim.store(db, actor, tenant, key, body, owner, generation)


def test_real_process_loss_and_interleaved_tenants(tmp_path, monkeypatch):
    untouched = tmp_path / "ignored.sqlite"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(untouched))
    receipt = sim.run()
    assert not untouched.exists()
    isolation = receipt["isolation"]
    assert isolation["processes"] == 4 and isolation["concurrent_connections"] == 8
    assert (
        isolation["attempts"]
        == isolation["cross_reads_blocked"]
        == isolation["cross_writes_blocked"]
        == 256
    )
    assert isolation["committed"] == isolation["replayed"] == 128
    recovery = receipt["recovery"]
    assert (
        recovery["committed"] == 3
        and recovery["replayed_receipts"] == 2
        and recovery["generation"] == 2
    )
    assert recovery["crash_before_commit"] == recovery["lost_ack_after_commit"] == 1
    assert recovery["rejoined_writer"] == "fenced"
    assert recovery["takeover_contenders"] == 2 and recovery["elected"] == 1


def test_identical_request_project_and_tenant_local_serial(database):
    first, created = write(database)
    assert created
    assert write(database) == (first, False)
    second, created = write(database, actor="user-two", tenant="two")
    assert created and first != second
    for tenant in sim.TENANTS:
        sim.check_disk(database, tenant, {"same": "first"})
    with pytest.raises(sim.Refused, match="replay_conflict"):
        write(database, body="modified")
    sim.check_disk(database, "one", {"same": "first"})


@pytest.mark.parametrize("actor", ["user-two", "missing", "USER-ONE"])
def test_foreign_or_unknown_identity_cannot_read_even_known_keys(database, actor):
    write(database)
    with pytest.raises(sim.Refused, match="tenant"):
        sim.read(database, actor, "one")
    with pytest.raises(sim.Refused, match="tenant"):
        write(database, actor=actor)
    sim.check_disk(database, "one", {"same": "first"})


def test_revoked_actor_cannot_use_replay_cache(database):
    write(database)
    with database:
        database.execute("UPDATE members SET active=0 WHERE actor='user-one'")
    with pytest.raises(sim.Refused, match="tenant"):
        write(database)
    with pytest.raises(sim.Refused, match="tenant"):
        sim.read(database, "user-one", "one")


def test_owner_reuse_does_not_reset_generation(database):
    write(database)
    sim.tick(database, 10)
    with pytest.raises(sim.Refused, match="fenced"):
        write(database)
    assert sim.takeover(database, "second") == 2
    with pytest.raises(sim.Refused, match="leased"):
        sim.takeover(database, "initial")
    sim.tick(database, 20)
    assert sim.takeover(database, "initial") == 3
    with pytest.raises(sim.Refused, match="fenced"):
        write(database, key="stale")
    with pytest.raises(sim.Refused, match="fenced"):
        write(database, key="stale", owner="second", generation=2)
    with pytest.raises(sim.Refused):
        sim.tick(database, 1)
    assert write(database, key="fresh", generation=3)[1]
    sim.check_disk(database, "one", {"same": "first", "fresh": "first"})


def test_error_after_writes_rolls_back_receipt_result_and_counter(database):
    def stop():
        raise sqlite3.OperationalError("simulated")

    with pytest.raises(sqlite3.OperationalError):
        sim.store(
            database,
            "user-one",
            "one",
            "test",
            "body",
            "initial",
            1,
            before_commit=stop,
        )
    sim.check_disk(database, "one", {})


def test_init_rejects_existing_file(tmp_path):
    source = tmp_path / "existing.sqlite"
    source.write_text("untouched")
    with pytest.raises(FileExistsError):
        sim.init(source)
    assert source.read_text() == "untouched"


@pytest.mark.parametrize("bad", [0, True, -1, 101])
def test_bounded_size(bad):
    with pytest.raises(sim.Refused):
        sim.run(bad)

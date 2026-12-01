"""Veritabanı gerekmez: havuz sahtedir."""

from unittest.mock import MagicMock

import oracledb
import pytest
from fastapi.testclient import TestClient

from app.main import Settings, create_app

KEY = "k" * 40
URL = "/api/v1/infa-whitelist/check"
OK = {"folder": "ORNEK_FOLDER", "workflow": "wf_m_ORNEK"}


def make(value=1, error=None, keys=KEY):
    pool = MagicMock()
    cur = pool.acquire.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = (value,)
    cur.execute.side_effect = error
    settings = Settings(_env_file=None, db_user="u", db_password="p", db_dsn="d", api_keys=keys)
    return TestClient(create_app(settings, pool)), cur


def get(client, params=OK, key=KEY):
    return client.get(URL, params=params, headers={"X-API-Key": key} if key else {})


def test_health_needs_no_key():
    assert make()[0].get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("key", [None, "yanlis", KEY + "x", KEY[:-1]])
def test_wrong_key_is_401_and_never_reaches_db(key):
    client, cur = make()
    assert get(client, key=key).status_code == 401
    cur.execute.assert_not_called()


def test_second_key_is_accepted():
    client, _ = make(keys=f"{'a' * 32}, {KEY}")
    assert get(client).status_code == 200


@pytest.mark.parametrize("keys", ["", "kisa", f"{KEY},kisa"])
def test_short_or_missing_key_stops_startup(keys):
    with pytest.raises(ValueError):
        make(keys=keys)


@pytest.mark.parametrize("params", [{}, {"folder": "F"}, {"workflow": "W"}, {"folder": "  ", "workflow": "W"},
                                    {"folder": "F" * 256, "workflow": "W"}])
def test_missing_parameter_is_400_and_never_reaches_db(params):
    client, cur = make()
    assert get(client, params).status_code == 400
    cur.execute.assert_not_called()


@pytest.mark.parametrize("value,flag", [(1, 1), (0, 0), ("1", 1), ("0", 0), (1.0, 1)])
def test_result_is_returned_as_0_or_1(value, flag):
    client, cur = make(value)
    r = get(client, {"folder": " ORNEK_FOLDER ", "workflow": "wf_m_ORNEK"})
    assert r.status_code == 200
    assert r.json() == {**OK, "is_unauthorized": flag}
    assert r.headers["Cache-Control"] == "no-store"
    assert cur.execute.call_args.args[1] == {"p_folder": "ORNEK_FOLDER", "p_workflow": "wf_m_ORNEK"}


@pytest.mark.parametrize("value", [None, 2, -1, 0.5, "", "evet"])
def test_unexpected_value_is_502_not_0(value):
    r = get(make(value)[0])
    assert r.status_code == 502
    assert "is_unauthorized" not in r.json()


def test_database_error_is_503_not_0():
    r = get(make(error=oracledb.DatabaseError("ORA-12541"))[0])
    assert r.status_code == 503
    assert "is_unauthorized" not in r.json()

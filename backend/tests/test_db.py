import stat

from sqlalchemy import text

from mytrader.db import make_engine


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_new_data_folder_and_database_are_private(tmp_path):
    db = tmp_path / "data" / "mytrader.db"
    engine = make_engine(f"sqlite:///{db}")
    assert mode(db.parent) == 0o700
    assert mode(db) == 0o600
    with engine.begin() as connection:
        connection.execute(text("create table t (x integer)"))
    assert mode(db) == 0o600


def test_an_existing_database_keeps_its_contents(tmp_path):
    url = f"sqlite:///{tmp_path}/data/mytrader.db"
    with make_engine(url).begin() as connection:
        connection.execute(text("create table t (x integer)"))
        connection.execute(text("insert into t values (7)"))
    with make_engine(url).connect() as connection:
        assert connection.execute(text("select x from t")).scalar() == 7


def test_memory_database_touches_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_engine("sqlite:///:memory:")
    assert list(tmp_path.iterdir()) == []

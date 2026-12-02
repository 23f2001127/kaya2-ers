"""The API reads the store from many threads at once: reads must never fail or come back empty under load."""

from concurrent.futures import ThreadPoolExecutor

from ers.state.repo import Repo


def test_concurrent_reads_and_writes(tmp_path):
    repo = Repo(tmp_path / "t.db")
    repo.put("meta", "p", "meta", {"as_of": "2026-12-22"})

    def work(i: int) -> bool:
        if i % 5 == 0:
            with repo.transaction():
                repo.put("runs", "p", f"r{i}", {"i": i})
        ok = repo.get("meta", "p", "meta") == {"as_of": "2026-12-22"}
        return ok and repo.count("meta", "p") == 1 and isinstance(repo.list("runs", "p"), list)

    with ThreadPoolExecutor(16) as ex:
        assert all(ex.map(work, range(800)))
    assert repo.count("runs", "p") == 160

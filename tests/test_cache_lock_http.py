import threading

from cyhoedduss.providers import model_probe as p


def test_parallel_writes_keep_every_result(tmp_path):
    path = tmp_path / "model_probe_cache.json"
    threads = [
        threading.Thread(target=p.record_usage_outcome, args=("groq", f"m{i}"),
                         kwargs={"chat_ok": True, "cache_path": path})
        for i in range(20)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(p.load_probe_cache(path)["groq"]) == 20

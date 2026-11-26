from app.fleet_status import fleet_summary


def test_fleet_summary_counts_and_order():
    f = fleet_summary()
    c = f["counts"]
    assert sum(c.values()) == 50 and c["quarantine"] > 0 and c["ok"] > 0
    order = [v["status"] for v in f["vehicles"]]
    assert order == sorted(order, key=lambda s: {"quarantine": 0, "attention": 1, "ok": 2}[s])
    assert all(v["reason"] for v in f["vehicles"])

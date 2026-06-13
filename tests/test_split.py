"""Split determinism + ~70/30 ratio + salt-dependence + exact-quota allocation."""
from src.split.main import allocate_stratified, assign, split_score


def test_deterministic_same_salt():
    assert split_score("row-abc", "salt1") == split_score("row-abc", "salt1")


def test_salt_changes_assignment_distribution():
    ids = [f"row-{i}" for i in range(2000)]
    a = [split_score(i, "saltA") for i in ids]
    b = [split_score(i, "saltB") for i in ids]
    # different salt => different scores (overwhelmingly)
    assert sum(1 for x, y in zip(a, b) if x == y) < 5


def test_ratio_close_to_target():
    ids = [f"row-{i}" for i in range(5000)]
    public = sum(1 for i in ids if assign(i, "salt", 0.70) == "public")
    frac = public / len(ids)
    assert 0.67 < frac < 0.73


def test_assignment_stable_across_runs():
    assert assign("xyz", "salt", 0.7) == assign("xyz", "salt", 0.7)


def test_exact_quota_per_stratum():
    # 25 rows in a stratum, 70/30 -> exactly 8 holdout (round(0.3*25)), no drift
    rows = [{"row_id": f"r{i}", "stratum": "fresh"} for i in range(25)]
    out = allocate_stratified(rows, "salt", 0.70)
    holdout = [r for r in out if r["split"] == "holdout"]
    assert len(holdout) == round(0.30 * 25) == 8
    # deterministic given salt
    out2 = allocate_stratified(rows, "salt", 0.70)
    assert {r["row_id"] for r in holdout} == {r["row_id"] for r in out2 if r["split"] == "holdout"}


def test_exact_quota_independent_per_stratum():
    rows = ([{"row_id": f"a{i}", "stratum": "fresh"} for i in range(10)]
            + [{"row_id": f"b{i}", "stratum": "sentinel"} for i in range(20)])
    out = allocate_stratified(rows, "salt", 0.70)
    fresh_hold = sum(1 for r in out if r["stratum"] == "fresh" and r["split"] == "holdout")
    sent_hold = sum(1 for r in out if r["stratum"] == "sentinel" and r["split"] == "holdout")
    assert fresh_hold == round(0.3 * 10) == 3
    assert sent_hold == round(0.3 * 20) == 6

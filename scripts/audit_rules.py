"""Аудит слоя правил по всем проверкам vehicles.json без вызова модели (0 ₽).

    python scripts/audit_rules.py

Ожидания считаются НЕЗАВИСИМО от backend/app/policy.py — прямо по разъяснениям заказчика (CLAUDE.md), и сверяются
с тем, что отдаёт assess(): решение, режим заявки, срок повторной диагностики, приоритет, несовпадение двигателя,
отсутствие английских кодов в текстах для механика, статус машины на панели главного механика.
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import fleet  # noqa: E402
from app.fleet_status import vehicle_status  # noqa: E402
from app.policy import assess  # noqa: E402

FUEL_OF = {"F08": "дизель", "F12": "бензин", "F13": "бензин"}
BASE = {"F02": "high", "F03": "high", "F14": "high", "F01": "medium", "F04": "medium", "F08": "medium", "F09": "medium",
        "F12": "medium", "F13": "medium", "F05": "low", "F06": "low", "F07": "low", "F10": "low", "F11": "low"}
LEVELS = ["low", "medium", "high"]
MISMATCH_CONTROL = {("M260EH47", "S-0079"), ("K354KC98", "S-0087"), ("Y652CK98", "S-0132")}
ENGLISH = re.compile(r"anomaly_score|confidence|signal_quality|check_failed|status\s*=|\b(low|medium|high)\b")


def expected(s: dict, v: dict) -> dict:
    """Ожидание по формулировкам заказчика."""
    if s["status"] == "check_failed" or s["signal_quality"] == "bad":
        return {"decision": "failed", "ticket": "forbidden"}
    if s["status"] == "normal":
        return {"decision": "normal", "ticket": "forbidden"}
    t, conf, score = s["anomaly_type"], s["confidence"], s["anomaly_score"]
    if t in FUEL_OF and v["fuel"] != FUEL_OF[t]:
        return {"decision": "mismatch", "ticket": "forbidden"}
    lvl = LEVELS.index(BASE[t])
    lvl = min(2, lvl + 1) if score >= 0.8 else max(0, lvl - 1) if score < 0.6 else lvl
    out = {"urgency": LEVELS[lvl]}
    if s["signal_quality"] == "warning" or conf < 0.60:
        out.update(decision="recheck", ticket="forbidden" if conf < 0.50 else "after_ack",
                   timing="before_trip" if t in ("F02", "F03") else "next_visit")
    else:
        out.update(decision="repair", ticket="allowed")
    return out


def main():
    problems, decisions, checked = [], Counter(), 0
    mismatches = set()
    for v in fleet.vehicles():
        for s in v["sessions"]:
            checked += 1
            e, a = expected(s, v), assess(s, v)
            key = f"{v['vehicle_id']}/{s['session_id']} ({v['engine_model']}, {s['status']}, {s['anomaly_type']}, " \
                  f"conf {s['confidence']}, {s['signal_quality']})"
            decisions[a["decision"]] += 1
            if a["decision"] == "mismatch":
                mismatches.add((v["vehicle_id"], s["session_id"]))
            if a["decision"] != e["decision"]:
                problems.append(f"{key}: решение {a['decision']}, ожидалось {e['decision']}")
            if a["ticket_policy"] != e["ticket"]:
                problems.append(f"{key}: заявка {a['ticket_policy']}, ожидалось {e['ticket']}")
            if "timing" in e and a.get("recheck_timing") != e["timing"]:
                problems.append(f"{key}: срок повторной диагностики {a.get('recheck_timing')}, ожидалось {e['timing']}")
            if "urgency" in e and a["urgency"] != e["urgency"]:
                problems.append(f"{key}: приоритет {a['urgency']}, ожидалось {e['urgency']}")
            text = " ".join(a["basis"]) + " " + (a.get("urgency_basis") or "") + " " + a["title"]
            if ENGLISH.search(text):
                problems.append(f"{key}: английский код в тексте для механика: {ENGLISH.search(text).group(0)}")
            if a["decision"] in ("failed", "normal", "mismatch") and a["ticket_policy"] != "forbidden":
                problems.append(f"{key}: при «{a['decision']}» заявка не должна быть доступна")
        # статус на панели главного механика — по последней проверке
        st = vehicle_status(v)
        last = assess(v["sessions"][-1], v)
        exp_st = "ok" if last["decision"] == "normal" else \
                 "quarantine" if last["decision"] == "repair" and last["urgency"] == "high" else "attention"
        if st["status"] != exp_st:
            problems.append(f"{v['vehicle_id']}: на панели {st['status']}, ожидалось {exp_st}")
        if ENGLISH.search(st["reason"]):
            problems.append(f"{v['vehicle_id']}: английский код в причине на панели: {st['reason']}")
    if mismatches != MISMATCH_CONTROL:
        problems.append(f"несовпадения двигателя: {sorted(mismatches)}, контрольные заказчика: {sorted(MISMATCH_CONTROL)}")
    print(f"Проверок: {checked}; решения: {dict(decisions)}")
    print(f"Несовпадения двигателя: {sorted(mismatches)}")
    print("Расхождений нет" if not problems else f"Расхождений: {len(problems)}\n  " + "\n  ".join(problems))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()

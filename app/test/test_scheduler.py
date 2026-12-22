#!/usr/bin/env python3
"""Offline unit test for TuBu's proactive scheduler state machine (no server needed)."""
import asyncio
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
os.environ["TUBU_DATA"] = os.path.join(_HERE, "tmp_data")
os.makedirs(os.environ["TUBU_DATA"], exist_ok=True)
# copy needed data files into tmp dir so the real state is untouched
import shutil
for fn in ("message_bank.json", "memory.json"):
    src = os.path.join(_HERE, "..", "..", "data", fn)
    if os.path.exists(src):
        shutil.copy(src, os.path.join(os.environ["TUBU_DATA"], fn))

import server as S

sent = []


async def fake_send_proactive(stage, cats=None):
    cats = cats or S.proactive_category(S.now(), stage)
    bubbles = []
    for c in cats:
        bubbles.extend(S.bank_pick(c, 1))
    sent.append((stage, cats, bubbles))


S.send_proactive = fake_send_proactive
T = [1_800_000_000.0]  # fake wall clock (a fixed timestamp)
S.now = lambda: T[0]


def tick(t):
    T[0] = t
    asyncio.run(S.scheduler_tick())


def local_ts(hour, minute=0, day=15):
    # build a timestamp for a specific local hour today
    from datetime import datetime
    d = datetime(2026, 12, day, hour, minute, 0)
    return d.timestamp()


# ---------------- scenario 1: idle -> escalation ladder
def scenario_idle_escalation():
    sent.clear()
    S.state.update({"last_user_ts": 0, "last_her_ts": 0, "busy_until": 0, "after_busy_pending": False, "stage": 0, "next_action_ts": 0})
    S.boot_ts = local_ts(14, 0, 15)
    t0 = S.boot_ts
    S.settings["quiet_hours"] = "01:30-08:00"
    # at +5s: nothing yet (threshold 8-16s)
    tick(t0 + 5)
    assert not sent, "should not send before threshold"
    # at +20s: first proactive, stage -> 1
    tick(t0 + 20)
    assert len(sent) == 1 and S.state["stage"] == 1, (len(sent), S.state["stage"])
    first_next = S.state["next_action_ts"]
    assert t0 + 20 + 60 < first_next < t0 + 20 + 200, first_next - (t0 + 20)
    # just before next: nothing
    tick(first_next - 1)
    assert len(sent) == 1
    # after: follow-up (stage 1 -> 2)
    tick(first_next + 1)
    assert len(sent) == 2 and S.state["stage"] == 2, (len(sent), S.state["stage"])
    # escalate to 3, 4
    for want in (3, 4):
        nt = S.state["next_action_ts"]
        tick(nt + 1)
        assert S.state["stage"] == want, (S.state["stage"], want)
    assert len(sent) == 4
    # stage 4 cool-down loop keeps going but with long delays
    nt = S.state["next_action_ts"]
    assert nt - T[0] >= 400, "cool-down delay should be long"
    tick(nt + 1)
    assert S.state["stage"] == 4 and len(sent) == 5
    print("PASS idle escalation ladder:", [(s, c) for s, c, _ in sent])
    for s, c, b in sent:
        print("     stage", s, c, "->", b)


# ---------------- scenario 2: busy flow
def scenario_busy():
    sent.clear()
    S.state.update({"stage": 0, "next_action_ts": 0, "busy_until": 0, "after_busy_pending": False, "day_key": "2026-12-15", "user_msgs_today": 0})
    t0 = local_ts(15, 0, 15)
    T[0] = t0
    S.boot_ts = t0 - 100
    S.register_user_activity("i'm busy studying for 1 hour, talk later")
    bu = S.state["busy_until"]
    assert S.state["after_busy_pending"] is True
    assert 3600 < (bu - t0) < 3600 + 130, bu - t0
    # during busy: no messages even long after user msg
    tick(t0 + 1800)
    assert not sent, "no proactive while busy"
    # 1 second before busy_until: still nothing
    tick(bu - 1)
    assert not sent
    # after busy_until: after_busy check-in with 1-2 bubbles, stage becomes 1
    tick(bu + 1)
    assert len(sent) == 1 and S.state["stage"] == 1 and S.state["after_busy_pending"] is False, (sent, S.state)
    assert "after_busy" in sent[0][1] or "miss_you" in sent[0][1], sent[0][1]
    print("PASS busy flow: busy_until=+%ds; after-busy drop cats=%s bubbles=%s" % (bu - t0, sent[0][1], sent[0][2]))
    # user replies -> stage resets, busy cleared
    T[0] = bu + 30
    S.register_user_activity("ok free bhaye aaba")
    assert S.state["stage"] == 0 and S.state["busy_until"] == 0.0 and S.state["after_busy_pending"] is False
    print("PASS user reply resets stage/busy")


# ---------------- scenario 3: busy without duration (exam)
def scenario_busy_no_duration():
    sent.clear()
    S.state.update({"stage": 0, "busy_until": 0, "after_busy_pending": False})
    t0 = local_ts(16, 0, 15)
    T[0] = t0
    S.boot_ts = t0 - 100
    S.register_user_activity("exam aaja thiyo, padhna baschu")
    bu = S.state["busy_until"] - t0
    assert 1800 <= bu <= 4700, bu
    print("PASS busy(exam) default duration +%ds" % bu)


# ---------------- scenario 4: quiet hours
def scenario_quiet_hours():
    sent.clear()
    S.state.update({"stage": 0, "busy_until": 0, "after_busy_pending": False, "last_user_ts": 0, "last_her_ts": 0, "next_action_ts": 0})
    night = local_ts(3, 30, 15)
    S.boot_ts = night - 5
    tick(night + 30)
    assert not sent, "quiet hours should block proactive when user inactive"
    # if user was active within 15 minutes, allowed (waits 4-9 min after their last message first)
    S.state["last_user_ts"] = night + 10
    tick(night + 10 + 600)
    assert len(sent) == 1, "active user overrides quiet hours"
    print("PASS quiet hours: blocked when inactive, allowed when user was just active")


# ---------------- scenario 5: daily attention check (evening)
def scenario_attention():
    sent.clear()
    t0 = local_ts(20, 30, 15)
    T[0] = t0
    S.boot_ts = t0 - 5000
    S.state.update({"stage": 0, "busy_until": 0, "after_busy_pending": False, "last_user_ts": t0 - 3600, "last_her_ts": t0 - 3500,
                    "next_action_ts": 0, "user_msgs_today": 2, "attention_day": "", "day_key": "2026-12-15"})
    tick(t0 + 2)
    assert len(sent) == 1 and S.state["attention_day"] != "", sent
    assert "sad_ignored" in sent[0][1] or "angry_ignored" in sent[0][1], sent[0][1]
    print("PASS daily neglect check:", sent[0][1], sent[0][2])
    # next tick same evening: no duplicate
    tick(t0 + 300)
    assert len(sent) == 1 or S.state["stage"] != 0
    print("PASS attention sent once per day")


if __name__ == "__main__":
    scenario_idle_escalation()
    scenario_busy()
    scenario_busy_no_duration()
    scenario_quiet_hours()
    scenario_attention()
    print("\nALL SCHEDULER TESTS PASSED")

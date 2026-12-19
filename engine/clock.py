"""The world clock. Moves the entity through its day at the speed you choose.

  06:00 wake       sleep -> off. Reads yesterday, sets an intention
  shift start      off -> on_table      (times come from the job file)
  meal break       on_table -> meal_break -> on_table
  shift end        on_table -> off
  +1 hour          personal time: curiosity sessions while it has the focus
  23:00 sleep      off -> sleep. Reflect, dream, fade, rest -> next day at 06:00

World time only moves while this runs. Stop it (Ctrl+C), turn off the VM, or
`touch ~/world/PAUSED`, and time is frozen; it continues from the same minute.
There is no catching up.

Run a simulated week fast:   python -m engine.clock --speed 1440 --days 7
Watch a day unfold:          python -m engine.clock --speed 60 --days 1
Where/when is it now:        python -m engine.clock status
"""
import argparse
import time
from datetime import datetime
from engine import config, curiosity, db, emotions, identity, meters, sleep, state, wake

PAUSE_FILE = config.ROOT / "PAUSED"
LOG = config.ROOT / "logs" / "clock.log"

WAKE, SLEEP = 6 * 60, 23 * 60


def schedule():
    """Today's blocks. Work times come from the current job file (see state.job_settings)."""
    job = state.job_settings()
    start, end = state.to_minutes(job["shift_start"]), state.to_minutes(job["shift_end"])
    meal = state.to_minutes(job["meal_break_at"])
    meal_end = meal + int(job["meal_break_minutes"])
    blocks = [(WAKE, "wake"), (start, "work"), (end, "clock_out"), (min(end + 60, SLEEP - 60), "personal"), (SLEEP, "sleep")]
    if start < meal < end:
        blocks += [(meal, "break"), (meal_end, "work")]
    return sorted(blocks)


RETRY_BLOCK_AFTER = 120    # seconds to wait before retrying a block that failed
SESSIONS_PER_EVENING = 2   # curiosity sessions (each is one slow model call on a CPU)


# ---- world time -------------------------------------------------------------
def _get(key, default):
    with db.conn() as c:
        row = c.execute("SELECT value FROM world WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def _set(key, value):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO world(key, value) VALUES (?,?)", (key, str(value)))


def get_minute():
    return int(_get("minute", WAKE))


def set_minute(m):
    _set("minute", m)


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def activity():
    return _get("activity", "asleep")


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} | day {db.get_day()} {hhmm(get_minute())} | {msg}"
    print(line)
    with LOG.open("a") as f:
        f.write(line + "\n")


# ---- what happens in each block --------------------------------------------
def do_wake():
    state.go(state.OFF, "woke up")
    _set("activity", "waking up")
    wake.main()


def do_work():
    back = state.get() in (state.SHORT_BREAK, state.MEAL_BREAK)
    state.go(state.ON_TABLE, "back from break" if back else "shift started")
    _set("activity", "dealing")
    log("on the table")


def do_break():
    state.go(state.MEAL_BREAK, "meal break")
    _set("activity", "on a meal break")
    minutes = int(state.job_settings()["meal_break_minutes"])
    meters.apply("break", minutes / 60)
    log(f"meal break. {meters.describe()}")


def do_clock_out():
    state.go(state.OFF, "shift ended")
    _set("activity", "off the clock")
    db.add_episode("work", f"I finished my shift on day {db.get_day()}.", importance=0.3)
    log(f"clocked out. {meters.describe()}")


def do_personal():
    _set("activity", "free time")
    results = curiosity.session(SESSIONS_PER_EVENING)
    for r in results:
        log(f'explored "{r["topic"]}" (satisfaction {r["satisfaction"]:.1f})')
    if not results:
        log("rested instead of exploring")


def do_sleep():
    state.go(state.SLEEP, "bedtime")
    _set("activity", "asleep")
    with db.conn() as c:
        c.execute("DELETE FROM world WHERE key LIKE 'done:%'")
    sleep.main(next_day=True)   # also moves the world to the next day at 06:00


BLOCKS = {"wake": do_wake, "work": do_work, "break": do_break, "clock_out": do_clock_out,
          "personal": do_personal, "sleep": do_sleep}


def hourly(minute):
    """Small changes every world hour, depending on what it's doing."""
    emotions.decay(1)
    if state.get() == state.ON_TABLE:
        meters.apply("dealing", 1)


# ---- the loop ---------------------------------------------------------------
def run(speed, days):
    db.init()
    meters.ensure()
    emotions.ensure()
    curiosity.ensure()
    state.ensure()
    start_day = db.get_day()
    seconds_per_world_minute = 60.0 / speed
    log(f"clock started for {identity.name()} at speed {speed:g} (1 world hour = {60 / speed * 60:.1f} real s)")
    try:
        while db.get_day() < start_day + days:
            if PAUSE_FILE.exists():
                time.sleep(5)
                continue
            day, minute = db.get_day(), get_minute()

            # run any block that starts now and hasn't run yet today
            failed = False
            for at, name in schedule():
                key = f"done:{day}:{at}:{name}"
                if minute < at or _get(key, "") == "1":
                    continue
                if at < minute - 60 and name != "sleep":
                    _set(key, "1")
                    continue  # long past (e.g. started mid-day); don't run it late
                log(f"-> {name}")
                try:
                    BLOCKS[name]()
                except Exception as e:  # noqa: BLE001 - keep the world alive; retry this block
                    log(f"!! {name} failed: {type(e).__name__}: {e}. Retrying in {RETRY_BLOCK_AFTER}s "
                        "(Ctrl+C to stop; time is frozen meanwhile)")
                    time.sleep(RETRY_BLOCK_AFTER)
                    failed = True
                    break
                _set(key, "1")  # only marked done once it finished (Ctrl+C mid-block reruns it)
                if db.get_day() != day:  # slept into a new day
                    break
            if failed or db.get_day() != day:
                continue  # retry the failed block without moving time, or start the new day

            # advance one world hour (to the next block if that's sooner)
            nxt = min([at for at, _ in schedule() if at > minute] + [minute + 60])
            nxt = min(nxt, (minute // 60 + 1) * 60)
            time.sleep(seconds_per_world_minute * (nxt - minute))
            set_minute(nxt)
            if nxt % 60 == 0:
                hourly(nxt)
    except KeyboardInterrupt:
        log("clock stopped; world time frozen")
        return
    log(f"finished {days} world day(s)")


def status():
    db.init()
    paused = " (PAUSED)" if PAUSE_FILE.exists() else ""
    print(f"{identity.name()}: world day {db.get_day()}, {hhmm(get_minute())}, {activity()}{paused}")
    print(f"state: {state.describe()}")
    print(f"energy: {meters.describe()}")
    print(f"feeling: {emotions.describe()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "status"])
    ap.add_argument("--speed", type=float, default=60,
                    help="world minutes per real minute (1 = real time, 60 = an hour a minute, 1440 = a day a minute)")
    ap.add_argument("--days", type=int, default=1, help="stop after this many world days")
    a = ap.parse_args()
    status() if a.command == "status" else run(a.speed, a.days)

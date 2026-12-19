"""Moves the world clock forward one day. (Phase 2 replaces this with the real clock.)"""
from engine import db

db.init()
db.set_day(db.get_day() + 1)
print(f"It is now world day {db.get_day()}.")

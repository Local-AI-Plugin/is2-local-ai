"""v11: v10 with the answer format reordered so Missing comes before Overall validity."""
from v10 import *  # noqa: F401,F403
from v10 import SYSTEM as V10_SYSTEM

OLD = ("Overall validity: whether the evidence establishes overall validity, and why.\n"
       "Missing: the evidence needed for any conclusion you could not support.")
NEW = ("Missing: the evidence needed for any conclusion you could not support.\n"
       "Overall validity: whether the evidence establishes overall validity, and why.")
assert OLD in V10_SYSTEM
SYSTEM = V10_SYSTEM.replace(OLD, NEW).replace("these five labelled lines", "these five labelled lines, in this order")

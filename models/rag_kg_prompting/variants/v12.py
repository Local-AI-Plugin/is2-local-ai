"""v12: v11 (Missing before Overall validity) with a neutral Overall validity description,
so the field cannot be copied as a sentence starter."""
from v11 import *  # noqa: F401,F403
from v11 import SYSTEM as V11_SYSTEM

OLD = "Overall validity: whether the evidence establishes overall validity, and why."
NEW = "Overall validity: established or not established, then the reason."
assert OLD in V11_SYSTEM
SYSTEM = V11_SYSTEM.replace(OLD, NEW)

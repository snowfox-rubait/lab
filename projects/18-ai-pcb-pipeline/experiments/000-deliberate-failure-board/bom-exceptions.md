# BOM exceptions — one `REF: reason` per line; `#` comments ignored.
#
# This file is intentionally EMPTY of exceptions. C1's 0201 footprint
# is a deliberate fault (FAULT 2) and must NOT be excepted — the BOM
# check is supposed to fail on it. Add an exception here only when a
# denylisted footprint is genuinely justified for a real board.
#
# Example (commented out — do not uncomment for this board):
# C1: 0201 is the only package for this value

# Official clarifications from the organisers

1. **reason_codes:** "When there are multiple reason codes including NONE, there is no need to include NONE."
   Our reading: `reason_codes` lists the reasons of all matched rules, in evaluation order, de-duplicated,
   with `NONE` dropped whenever another reason exists (`["NONE"]` if nothing else remains). No match gives
   `[default.reason]`. Pipeline codes (`ACCOUNT_FROZEN`, `INSUFFICIENT_FUNDS`, `HOLD_CAPACITY_EXCEEDED`)
   replace the list. Covered by `tests/test_reason_codes.py`.

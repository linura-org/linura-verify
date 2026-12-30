# 0077 · Matched H5 evaluation records

## Decision

H5 compares human, scripted and optional AI attempts only when every record
uses the same held-out goal set, checker identity, contract, seed and resource
budgets. Every goal needs exactly one terminal attempt. A timeout, unsupported
case, error or failed proof remains in the denominator.

The result reports checked counts, failed counts, a deterministic checked-rate
fraction, median elapsed time and inference-token totals. It is diagnostic
only. It cannot establish productivity, superiority, qualification or a
production permission. Inference and proof bytes are measurements, not trust
inputs.

## Reproduce

tools/h5.py validates and compares records. tests/test_h5.py exercises goal and
contract drift, duplicate or missing goals, budget overflow, status mismatch,
non-held-out inputs and duplicate strategies. Use the fixed seed and budget
from the experiment record; retain incomplete runs and raw failures.

This milestone does not add a model adapter or claim an AI result. It provides
the control boundary for a later H2 search study and a H5 reproduction.

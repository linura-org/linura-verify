"""Q01 wiring check with real direct and stored replay on a single build host."""

import json

from tools import evidence, native, repository, reproduction, trust
from tools.benchmark import phase


def exercise(checked, restored, original, context):
    first = json.loads(checked, object_pairs_hook=repository.unique_object)
    second = json.loads(restored, object_pairs_hook=repository.unique_object)
    with phase("s4.reproduction", plan=context["plan"], packet=context["packet"],
               report=trust.digest(checked), entries=len(native.ENTRIES)):
        args = dict(expect_plan=context["plan"], expect_packet=context["packet"],
                    host_receipts=context["host_receipts"])
        result = reproduction.compare(first, second, original, **args)
        origins = {side: dict(receipt=trust.digest(receipt), report=trust.digest(raw))
                   for side, receipt, raw in zip(("first", "second"), context["host_receipts"],
                                                 (checked, restored), strict=True)}
        repository.require(result["gaps"] == [] and result["qualification"] == "INCONCLUSIVE"
                           and result["independence_verified"] is False and result["origins"] == origins
                           and result["first"]["report"] == trust.digest(checked)
                           and evidence.canonical(first) == checked, "Q01 reproduction disagreement")
        args["expect_plan"] = trust.digest(b"different reviewer plan")
        stale = reproduction.compare(first, second, original, **args)
        repository.require(stale["gaps"] == [dict(field="plan", side=s) for s in ("first", "second")],
                           "Q01 accepted two copies of the wrong plan")

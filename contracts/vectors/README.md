# Evidence test vectors

The v1 files test whether two implementations produce exactly the same bytes. Each file contains one compact JSON object with sorted keys and a single LF newline at the end. Indentation or Windows line endings change the byte count and digest, even when a JSON viewer shows the same values.

To read a formatted copy in your terminal, run this from the repository root.

```sh
python3 -m json.tool contracts/vectors/v1/decision.json
```

On Windows, use `py -3` in place of `python3`. Keep the original files unchanged.

The [request](v1/request.json) asks about `remaining`. The [graph](v1/graph.json) lists six obligations. The [bundle](v1/bundle.json) supplies no candidates, so the [decision](v1/decision.json) is `INCONCLUSIVE`. This example tests how the checker reports missing evidence.

Run `make test` to compare both encoders against the [published lengths and digests](../../docs/evidence-format.md#byte-vectors).

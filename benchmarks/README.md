# Benchmarks

Run `python benchmarks/run_benchmarks.py` from the repository root to measure a local instance.
The suite starts a separate backend process, drives it over HTTP, and executes real SSH commands
against a loopback mock host. See [docs/BENCHMARKS.md](../docs/BENCHMARKS.md) for methodology and the
reference result.

- `results/latest.json` is the last run; the console reads it through `/api/v1/ecosystem/benchmarks`.
- Each run also writes a timestamped copy so you can compare machines.
- Treat the numbers as local reference data, not a hosted claim.

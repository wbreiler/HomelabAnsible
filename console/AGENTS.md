# Nash Cloud

Follow the [deployment and test guide](README.md). Keep the collector read-only.
Keep PVE writes limited to the explicit power endpoint and the separate worker's
approved single-create plans. Keep Ansible limited to the packaged applications.
Never send credentials to the web process from the worker. Run test_runner.py.
Use only previews on the live worker during verification and discard them. Preserve the proxy,
Pocket ID subject, exact origin, live guest identity, state and action checks.
Use mock power requests in tests. Never exercise a live power change for testing.
Run the offline tests and production build after changes. Keep guest configuration
allowlisted. Never commit credentials, inventory snapshots or generated builds.

For Nash Cloud automation requests from Codex, use `console/nash` from the
repository root. Check `console/nash --json list` first. Review the exact job
before an authorized apply. Use the existing HCP workflow for HCP resources.
Never import those resources into runner state. Run test_cli.py after CLI changes.

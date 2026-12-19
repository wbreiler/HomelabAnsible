# Nash Cloud

Follow the [deployment and test guide](README.md). Keep the collector read-only.
Only the explicit guest power endpoint can mutate PVE. Preserve the proxy,
Pocket ID subject, exact origin, live guest identity, state and action checks.
Use mock power requests in tests. Never exercise a live power change for testing.
Run the offline tests and production build after changes. Keep guest configuration
allowlisted. Never commit credentials, inventory snapshots or generated builds.

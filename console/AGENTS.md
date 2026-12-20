# Nash Cloud

Follow the [deployment and test guide](README.md). Keep the collector read-only.
Keep PVE writes limited to the explicit power endpoint and the separate worker's
approved single-create plans. Keep Ansible limited to the packaged applications.
Never send credentials to the web process from the worker. Run test_runner.py.
Use only previews on the live worker during verification and discard them. Preserve the proxy,
Pocket ID subject, exact origin, live guest identity, state and action checks.
Keep one Instances page for VMs and LXCs. Preserve old Containers links. Derive the power request type from the selected guest.
Use mock power requests in tests. Never exercise a live power change for testing.
Run the offline tests and production build after changes. Keep guest configuration
allowlisted. Never commit credentials, inventory snapshots or generated builds.

For Nash Cloud automation requests from Codex, use `console/nash` from the
repository root. Check `console/nash --json list` first. Review the exact job
before an authorized apply. Use `console/nash terraform plan` for HCP and
`console/nash ansible-playbook PLAYBOOK --check` for registered applications.
Use `console/nash deploy PROFILE` for a new controller profile. Process a specific
queued phase with `console/nash work JOB_ID` after checking its ID, status and scope.
Preserve HCP state ownership and all destructive plan guards. Run test_controller.py.
Never import those resources into runner state. Run test_cli.py after CLI changes.

Use the runner for Shlink, Spot Dashboard, LibreSpeed and Show Dashboard.
Keep Spot collector tokens on the target. Run previews with the Mac watcher stopped.
The one-time agent trial used direct HCP submission from the Mac. Keep the
controller in place until dashboard submission has its own scoped identity.
Do not switch HCP execution mode without approval. See the HCP agent assessment in README.md.

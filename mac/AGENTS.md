# AGENTS.md

Guidance for AI agents working in the macOS provisioning project. Treat the
playbook and task files as the source of truth when prose documentation has
drifted.

## Scope and entry point

- VM 108 and its dedicated backup job were retired on 2026-10-29. The old
  `atlas-dev` alias and `10.10.40.9` address are historical. Verify a selected
  remote host before reuse. See `../proxmox/docs/macos-follow-up.md`.
- Run commands from `mac/`; this project has no inventory file.
- `dev-host.yml` is a separate, explicitly selected remote Intel development
  host entry point. Supply an inline `dev_host` inventory and SSH parameters.
  It never imports the local reset tasks. Vendor archives are version-pinned
  and checksum-verified in `dev-tools.yml`. Use the normal remote user, not
  root. See `DEV-HOST.md` for installation and recovery boundaries.
- `dev-vm.yml` applies the full `mac_dev` role to an explicitly selected remote
  Intel macOS VM. It uses `/usr/local` and `~/Applications`, rejects root and
  local execution, skips ARM-only container-compose, and preserves the original
  minimal bootstrap entry point.
- `main.yml` runs only against `localhost` with `connection: local`. It selects
  `mac_main`, `mac_dev`, or both through `mac_profiles` (default: `[main]`).
  Each role imports the shared CLT/Homebrew bootstrap in `tasks/`.
  `mac_main` owns personal apps, SSH client config, Dock, and desktop defaults.
  `mac_dev` owns development tools, shell, Git, hosts, optional remote access,
  and AC power settings. Both roles can run independently. The dev marker at
  `/Library/Application Support/HomelabAnsible/mac-dev` prevents later main
  runs from resetting sleep. Combined runs skip personal sleep before the
  marker exists.
- `main.yml` remains Apple-silicon-specific with `/opt/homebrew`. Shared
  Homebrew bootstrap and `mac_dev` tasks use `homebrew_prefix`, supplied by
  each entry point. Preserve the local platform guard. Platform-dependent
  shell, startup, and readiness files are in `templates/`. Editor settings
  are no longer managed.
- Several tasks overwrite user configuration files from `files/` or
  `templates/`, using Ansible backups where configured. Review both the task and
  source file before changing such behavior.

## Common commands

```bash
make install                       # Install requirements.yml collections
make run-main                      # Apply everyday setup; prompts for sudo
make run-dev REMOTE_ACCESS=true    # Apply dedicated development setup
make run-both                      # Apply both with outbound-only SSH
make run-tags PROFILE=dev TAGS=homebrew        # Apply one tag
make run-tags TAGS=defaults,dock   # Apply multiple tags
make check PROFILE=dev             # Development check mode; prompts for sudo
ansible-lint main.yml              # Lint from this directory
ansible-playbook main.yml --syntax-check
make validate                     # Local syntax, lint, and role-contract checks
```

Check mode is not runtime verification. Some command, shell, Homebrew, MAS,
Dock, and macOS-defaults operations may be incomplete or noisy in check mode;
do not claim convergence without an authorized live run and relevant
post-change checks.

## Task map

| File | Tag(s) | Current behavior |
| --- | --- | --- |
| `tasks/xcode_clt.yml` | `xcode` | Detects and, when absent, installs Xcode Command Line Tools with `softwareupdate`. |
| `tasks/homebrew.yml`, `roles/*/tasks/homebrew.yml` | `homebrew` | Shared Homebrew bootstrap plus role package lists. Main owns taps, Dock prerequisites, and sudo-touchid. Only main package loops tolerate failures. |
| `roles/mac_dev/tasks/remote_access.yml` | `remote_access` | Adds the current user to SSH/Screen Sharing access groups, enables services, configures AC power, and installs a read-only smoke check. macOS privacy consent can require manual setup. |
| `roles/mac_main/tasks/mas.yml` | `mas` | Installs App Store apps as root with `mas`; the user must already be signed in and some apps depend on account entitlement. |
| `roles/mac_dev/tasks/shell.yml` | `shell` | Installs Oh My Zsh, deploys `zshrc`/`zprofile`, manages pyenv Python and selected global pip/npm packages, and sets zsh as the login shell. |
| `roles/mac_dev/tasks/git.yml` | `git` | Sets the global Git name/email and installs Git LFS hooks; commit signing is not configured. |
| `roles/mac_main/tasks/ssh.yml` | `ssh` | Deploys SSH configuration for the 1Password agent and preserves existing agent preferences; it does not manage private keys. |
| `roles/mac_dev/tasks/hosts.yml` | `hosts` | Replaces the Ansible-managed block in `/etc/hosts`; requires privilege escalation. |
| `roles/mac_main/tasks/dock.yml` | `dock` | Destructively replaces the user's Dock layout, then restarts Dock. |
| `roles/mac_main/tasks/macos_defaults.yml` | `defaults`, `macos` | Applies user and privileged defaults, power settings, and host naming, then restarts Finder and SystemUIServer. Some settings require logout or reboot. |

Dev `ssh` and `remote_access` also import `roles/mac_dev/tasks/ssh.yml`.
Both roles reuse `tasks/ssh_client.yml` for the homelab client config, socket
directory, and six public key selectors. With `mac_dev_remote_access: true`,
dev also adds incoming authorized keys (default: cluster.pub), preserving existing entries. `startup` installs and
loads the desktop login agent when a GUI session exists. `MINI-BOOTSTRAP.md`
covers the full fresh-install procedure, including transfer of unpushed commits.
`MINI-RECOVERY.md` covers recovery and separate restart/cold-boot acceptance
checks. `HOSTS-AUDIT.md` records verified addresses and unresolved legacy
entries. The dev role copies all three documents to `~/Developer/`.

## Managed user files

Files under `files/` are copied, and files under `templates/` are rendered:

- `templates/zshrc.j2` and `templates/zprofile.j2` provide the shell environment,
  aliases, Homebrew, and pyenv setup. Preserve native PATH precedence for
  noninteractive tools that inherit Homebrew settings.
- `ssh_config` contains homelab host/network rules and conditional 1Password
  agent wiring. Without the local socket it preserves the default agent.
- `ssh_public_keys/*.pub` are user-authorized public selectors. Never add
  private keys to this directory. Validate public files with `ssh-keygen -lf`.
- The browser setup guide documents manual extension, privacy consent, and
  account pairing. Never force-install an extension or grant TCC permissions.

Do not add private keys, tokens, passwords, or machine-local secrets. Private
SSH keys must remain outside this project.
The SSH tasks preserve `~/.config/1Password`. No agent TOML file is deployed.
Local `main.yml` defaults to outbound-only SSH. Set `mac_dev_remote_access: true`
for a dedicated host. `dev-vm.yml` retains incoming SSH and Screen Sharing.
The `mac_dev` role default still enables remote access. A new entry point
must explicitly select the intended policy, as `main.yml` does.

The October 28 package cleanup removed Claude, Claude Code, VS Code, OrbStack,
rar, MarkEdit, TimeMachineStatus, and Docker completion from managed lists.
It did not uninstall existing copies. Do not restore removed packages or
VS Code configuration without a new request.

## Dependencies and ordering

- `requirements.yml` installs `community.general`, which supplies the Homebrew,
  MAS, macOS defaults, and Git configuration modules.
- Homebrew installs `dockutil` before the Dock tasks use it during a full run.
- App Store tasks need an authenticated App Store session.
- sudo-touchid bootstrap writes `/etc/pam.d/sudo_local` under `become`, but its
  Homebrew login service must start as the normal user. Never run `brew services
  start sudo-touchid` as root; doing so can damage Homebrew path ownership.

## Safety and validation

- Inspect the exact tagged task before a live run. `homebrew`, `mas`, `shell`,
  `git` and `ssh` mutate the user's environment; `hosts`, `dock`, and
  `defaults` also affect system or visible session state.
- Obtain explicit user approval immediately before applying changes. Syntax,
  lint, and check-mode commands do not authorize a live playbook run.
- In particular, `dock` removes every existing Dock item before rebuilding it,
  and `defaults` changes power/hostname settings and restarts UI processes.
- Preserve the distinction between root-only setup and user-level Homebrew
  services. Do not run Homebrew itself under `sudo`.
- Validate YAML syntax and lint after changes. For a live tagged run, verify the
  affected files, defaults, services, applications, or UI state afterward.

## Manual responsibilities

The playbook does not restore private SSH or GPG keys and does not perform
license activation. Applications absent from the Homebrew cask and MAS lists
remain manual installs.

Bootstrap stops on a failed installer download or a missing Command Line Tools label.
The remote host playbook checks each executable before it skips extraction. Git LFS skips repository hooks.

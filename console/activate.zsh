# Source from an interactive zsh to route this checkout's supported commands.
typeset -g NASH_CHECKOUT=${${(%):-%x}:A:h:h}

function terraform {
  if [[ ${PWD:A} == "$NASH_CHECKOUT/terraform/proxmox" ]]; then
    case "$1" in
      plan|apply) "$NASH_CHECKOUT/console/nash" terraform "$@"; return ;;
    esac
  fi
  command terraform "$@"
}

function ansible-playbook {
  if [[ ${PWD:A} == "$NASH_CHECKOUT/proxmox" ]]; then
    case "$1" in
      librespeed-guests.yml|show-dashboard-guests.yml|shlink-guests.yml|spot-dashboard-guests.yml)
        "$NASH_CHECKOUT/console/nash" ansible-playbook "$@"; return ;;
    esac
  fi
  command ansible-playbook "$@"
}

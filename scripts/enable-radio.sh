set -euo pipefail

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
name=70-aula-s75pro-radio.rules
source_rule="$root/src/s75/udev/$name"
target="/etc/udev/rules.d/$name"

case "$*" in
    --dry-run) check_only=1 ;;
    "") check_only=0 ;;
    *) echo "Usage: bash scripts/enable-radio.sh [--dry-run]" >&2; exit 2 ;;
esac

printf 'S75 Studio  %s\n' "$target"
test -f "$source_rule"
if udevadm --help | grep -Eq '^[[:space:]]+verify[[:space:]]'; then
    udevadm verify "$source_rule"
fi

devices=()
for node in /sys/class/hidraw/hidraw*; do
    interface="$node/device/.."
    device="$interface/.."
    [[ -r "$interface/bInterfaceNumber" && -r "$device/product" ]] || continue
    [[ $(<"$interface/bInterfaceNumber") == 03 && $(<"$device/product") == "2.4G Dongle" ]] || continue
    [[ -r "$device/idVendor" && -r "$device/idProduct" ]] || continue
    case "$(<"$device/idVendor"):$(<"$device/idProduct")" in
        05ac:024f|0c45:fefe)
            devices+=("$node")
            printf 'Receiver control  /dev/%s\n' "$(basename -- "$node")"
            ;;
    esac
done

if (( check_only )); then exit 0; fi
if [[ -L "$target" ]] || { [[ -e "$target" ]] && ! cmp -s "$source_rule" "$target"; }; then
    echo "A different rule already exists at $target. Review it before installing." >&2
    exit 1
fi

if [[ ! -e "$target" ]]; then sudo install -D -m 0644 "$source_rule" "$target"; fi
sudo udevadm control --reload-rules
for node in "${devices[@]}"; do
    sudo udevadm trigger --action=add --settle "$node"
    path="/dev/$(basename -- "$node")"
    if [[ -r "$path" && -w "$path" ]]; then
        printf '%s  OK\n' "$path"
    else
        echo "Reconnect the receiver to apply the new rule."
    fi
done
if (( ${#devices[@]} == 0 )); then echo "Plug in your S75 Pro receiver."; fi

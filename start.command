#!/bin/bash
# macOS：双击启动交我赛并打开浏览器。
set -u
script_path="${BASH_SOURCE[0]}"
while [ -L "$script_path" ]; do
  script_dir="$(CDPATH= cd -- "$(dirname -- "$script_path")" && pwd)"
  destination="$(readlink "$script_path")"
  case "$destination" in
    /*) script_path="$destination" ;;
    *) script_path="$script_dir/$destination" ;;
  esac
done
script_dir="$(CDPATH= cd -- "$(dirname -- "$script_path")" && pwd)"
exec /bin/sh "$script_dir/start.sh" --open "$@"

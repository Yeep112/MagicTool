# 每個版本：做一份平常用過的狀態，再開三次，印 startup.log
for v in "$@"; do
  D="$RUNNER_TEMP/state_$(basename $v)"; W=$(cygpath -w $(realpath $v)); mkdir -p "$D"
  python tools/ab_startup_state.py "$W" "$(cygpath -w $D)" 2>/dev/null | tail -1 | cut -c1-120
  for i in 1 2 3; do python tools/ab_startup.py "$W" "$(cygpath -w $D)" 14 >/dev/null 2>&1 || true; done
  echo "@@ ==================== $(basename $v)"
  sed 's/^/@@ /' "$D/logs/startup.log" | grep -v "其中一段\|暖身" | tail -75
done

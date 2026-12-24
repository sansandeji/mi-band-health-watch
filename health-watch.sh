#!/system/bin/sh
# 手环预警。loop 由 /data/adb/service.d/health_watch.sh 开机以 root 常驻，每 30 分钟查一次；其他参数见 health-watch.py
PREFIX=/data/data/com.termux/files/usr
D=$(cd "$(dirname "$0")" && pwd); LOG=/data/adb/health-watch.log
py() { LD_LIBRARY_PATH=$PREFIX/lib $PREFIX/bin/python3 -I -B "$D/health-watch.py" "$@"; }
[ "$1" = loop ] || { py "$@"; exit $?; }
py start
while :; do
  py check >>$LOG 2>&1
  [ "$(wc -l <$LOG)" -gt 500 ] && { tail -n 200 $LOG >$LOG.t; mv $LOG.t $LOG; }
  sleep 1800
done

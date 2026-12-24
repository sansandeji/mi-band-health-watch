#!/data/data/com.termux/files/usr/bin/bash
# 在 Termux 里运行：bash install.sh   卸载：bash install.sh uninstall
# 安装位置默认 ~/.health-watch，可用 HW_DIR 改；HW_NO_SKILL=1 不装 Claude Code 技能
set -e
SRC=$(cd "$(dirname "$0")" && pwd); DIR=${HW_DIR:-$HOME/.health-watch}; SVC=/data/adb/service.d/health_watch.sh
SKILL=$HOME/.claude/skills/health-watch
su -c id >/dev/null 2>&1 || { echo "需要 root，并允许 Termux 使用"; exit 1; }
stop() {  # 按完整命令行找后台循环；普通 kill 要等 sleep 结束才生效。正在同步的进程不杀，让它自己收尾。
  # 不要写成 tr <cmdline：进程刚好退出时 toybox 的 tr 会死循环
  su -c 'for d in /proc/[0-9]*; do c=$(cat $d/cmdline 2>/dev/null | tr "\0" " "); case "$c" in "/system/bin/sh "*/health-watch.sh" loop "|"sh "*/health-watch.sh" loop ") p=${d#/proc/}; kill -9 $p $(pgrep -P $p -x sleep);; esac; done' || true
}
if [ "$1" = uninstall ]; then
  stop; su -c "[ -e /data/adb/health-watch.refreeze ] && pm disable-user --user 0 com.mi.health; rm -f $SVC /data/adb/health-watch.json /data/adb/health-watch.log /data/adb/health-watch.lock /data/adb/health-watch.refreeze"
  rm -f "$DIR/health-watch.py" "$DIR/health-watch.sh" "$SKILL/SKILL.md"; rmdir "$DIR" "$SKILL" 2>/dev/null || true
  echo "已卸载（config.json 如果有，保留在 $DIR）"; exit 0
fi
command -v python3 >/dev/null || pkg install -y python
mkdir -p "$DIR"; cp "$SRC/health-watch.py" "$SRC/health-watch.sh" "$DIR/"
su -c "sh '$DIR/health-watch.sh' report" || { echo "读不到手环数据，没有继续安装"; exit 1; }
T=$(mktemp); cat >"$T" <<EOF
#!/system/bin/sh
# 开机启动手环预警（要等首次解锁后才读得到 Termux 的文件）
S=$DIR/health-watch.sh
( while [ ! -f \$S ]; do sleep 60; done; exec setsid /system/bin/sh \$S loop ) </dev/null >/dev/null 2>&1 &
EOF
stop; su -c "mkdir -p /data/adb/service.d; cp '$T' $SVC; chmod 755 $SVC; sh $SVC"; rm -f "$T"
if [ -z "$HW_NO_SKILL" ]; then mkdir -p "$SKILL"; sed "s#__DIR__#$DIR#g" "$SRC/skill/SKILL.md" >"$SKILL/SKILL.md"; fi
echo "装好了，后台已启动。测试通知：su -c \"sh $DIR/health-watch.sh test\""

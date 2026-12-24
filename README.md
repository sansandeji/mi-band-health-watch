# 小米手环健康预警 mi-band-health-watch

在 root 过的安卓手机上，自动读取小米手环的心率和睡眠数据，和**你自己过去 30 天**比。明显偏高就提醒你，让你在感冒、发烧之前有机会早点注意到。数据只在手机本地读取，脚本不上传任何内容。

> ⚠️ 这不是医疗器械，也不能诊断疾病。没有提醒不代表没生病，有提醒也不代表生病了。身体不舒服请看医生。

*English: a root-only Android/Termux script that reads Mi Band heart rate and sleep data locally from the Mi Fitness (China edition, `com.mi.health`) database and notifies you when it rises well above your own 30-day baseline. Not a medical device.*

## 怎么判断

| 级别 | 睡眠心率（两个都要超） | 白天坐着不动时的心率（连续 4 个有效半小时） | 提醒方式 |
|---|---|---|---|
| 黄 | 平均 +7，最低 +5 | +12 | 通知 |
| 红 | 平均 +10，最低 +8 | +18 | 通知 + 小米日历闹钟 |

- 同一次偏高只在变重时再提醒，恢复后告诉你一声。
- 喝酒、熬夜、训练、长途飞行、经期等也会抬高心率，会有误报。
- 默认阈值**只用一个人的数据调过**，请先用 `replay` 看看在你自己身上会提醒多少次，再改配置。
- 至少要有 10 天左右的数据才开始判断。

## 需要什么

- 已 root 的安卓手机（Magisk、KernelSU、SukiSU 等，支持 `/data/adb/service.d`）
- [Termux](https://github.com/termux/termux-app)，并允许它使用 root
- 国内版「小米运动健康」（`com.mi.health`），已登录并绑定手环

只在一台小米手机、小米运动健康 3.62.0 上测过。其他机型、其他版本不保证能用；App 升级后也可能失效。

## 安装

```bash
pkg install git python
git clone https://github.com/sansandeji/mi-band-health-watch
cd mi-band-health-watch
bash install.sh
```

默认装到 `~/.health-watch`，开机自启。同时会装一个 [Claude Code](https://claude.com/claude-code) 技能（`~/.claude/skills/health-watch`），可以直接问它手环数据；不需要就用 `HW_NO_SKILL=1 bash install.sh`。

卸载：`bash install.sh uninstall`

## 命令

```bash
su -c "sh $HOME/.health-watch/health-watch.sh report"   # 看近 7 天，和平时比
su -c "sh $HOME/.health-watch/health-watch.sh replay"   # 用历史数据演练，看会提醒几次
su -c "sh $HOME/.health-watch/health-watch.sh test"     # 发一条测试通知
```

## 改配置

把 `config.example.json` 复制成 `~/.health-watch/config.json` 再改，只写要改的项也行，下一轮自动生效。

| 项 | 意思 |
|---|---|
| `utc_offset` | 时区，北京时间是 8 |
| `hours` | 只在这段时间检查和提醒 |
| `night_yellow` / `night_red` | 睡眠的平均、最低心率比平时高多少 |
| `day_yellow` / `day_red` / `day_blocks` | 白天静坐心率高多少、连续几个半小时 |
| `frozen_sync_minutes` | App 被停用时，最多多久临时启用一次 |
| `alarm` / `calendar_id` | 红色级别要不要建小米日历闹钟，建在哪个日历 |

## 它会对手机做什么

每 30 分钟运行一次，以 root 身份：

1. 在后台启动小米运动健康的保活服务，并发送它的小组件同步广播，让它从手环拉数据，不会弹到前台。
2. 如果这个 App 被冻结工具停用了，会**临时启用，同步完再停用**，默认最多每 2 小时一次。
3. 以只读方式打开它的本地数据库，不修改里面的数据。
4. 需要时发系统通知；红色级别会往系统日历里加一条带闹钟的日程。

状态和日志在 `/data/adb/health-watch.*`，日志里有心率和睡眠数字，发给别人之前先看一眼。

## 许可

MIT。和小米公司没有关系。

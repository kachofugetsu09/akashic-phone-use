# phone-use (Akashic Android 端侧前后台双模控制插件)

独立外置插件仓库（支持 `plugin-install` 热安装与热重载），为 Akashic Agent 提供 Android 手机**后台独立虚拟屏（`VirtualDisplay`）+ 亮屏前台主屏**双模操控能力，同时包含 UID 2000 Shell、文件收发与低功耗事件流，且严格保护对话 Prompt Cache。

## 架构与双模策略

1. **Prompt Cache 零污染（`always_on=False`）**：
   - 不在系统提示词或 `channel.origin` 注入动态设备状态；
   - 通过 `TOOLS.declare_group(ctx, always_on=False)` 注册，模型仅在需要操作手机时按需调用 `load_tools` 加载 `phone_devices`、`phone_observe`、`phone_action`、`phone_shell`、`phone_file`、`phone_events`、`device_subscribe`。
2. **前后台双模自动路由（`display="auto" | "background" | "foreground"`）**：
   - **已开启后台虚拟屏（UID 2000 助手在线）**：默认（`display="auto"`）走**后台独立虚拟屏**（`FLAG_TRUSTED | FLAG_OWN_DISPLAY_GROUP | FLAG_ALWAYS_UNLOCKED | FLAG_OWN_FOCUS | FLAG_STEAL_TOP_FOCUS_DISABLED` + `DISPLAY_IME_POLICY_LOCAL`），完全不打扰用户主屏；需要操作用户当前主屏时，显式传 `display="foreground"` 即可切到前台主屏。
   - **未开启后台虚拟屏（仅开启无障碍服务，`accessibility_only`）**：默认（`display="auto"`）**自动走前台主屏**，纯无障碍降级即可完成点击、滑动、输入、启动应用、截图与系统导航键操作。
   - **绝不静默降级**：显式指定 `display="background"` 但虚拟屏不可用时直接报错，绝不偷偷改操作主屏。
3. **前台主屏硬约束与保护**：
   - **必须亮屏解锁**：主屏熄屏报 `PHONE_SCREEN_OFF`，锁屏动作报 `PHONE_SCREEN_LOCKED`，绝不主动亮屏或绕过锁屏。
   - **顶部急停胶囊**：操作前台时主屏顶部显示极窄悬浮提示条与「停止」按钮（`TYPE_ACCESSIBILITY_OVERLAY`，无需额外悬浮窗权限），用户点击立即中止后续步骤并返回 `PHONE_USER_INTERRUPTED`。
   - **跨屏 `@编号` 隔离**：前后台控件编号按 `displayId` 隔离，串屏引用报 `PHONE_NODE_WRONG_DISPLAY`。
   - **收尾无侵入**：Turn 闭合 `finish` 仅释放后台虚拟屏（如有）并收起前台提示条，绝不关闭用户主屏应用。
4. **用户授权与明确接管（Ask / Takeover）**：
   - 在用户授权范围内操作，不因页面包含密码、验证码或支付文字而强制暂停。后台接管等待态（`takeover_reason`）阻止后台动作，支持 `hand_to_user` / `resume_from_user`；需要时也可显式传 `display="foreground"` 在主屏协助完成。
   - 设备报告 `FLAG_SECURE` 时如实提示 `CAPTURE LIMITED`，保留无障碍控件树而不中断观察。

## 手机端权限开启全指南（推荐全开）

通过 `/api/phone/apk` 安装 `akashic-shell-v0.8.0.apk` 后，引导页与设置页会显示 **5 项权限解锁进度**：

1. **通知权限** — 接收定时任务与主动提醒。
2. **忽略电池优化** — 保活长连接，减少锁屏断连。
3. **无障碍服务（必开）** — 立即解锁**亮屏前台操控**、控件树读取、输入与截图。
4. **无线调试配对 UID 2000 助手（强烈推荐）** — 解锁**后台独立虚拟屏**、`phone_shell`、`phone_file`，并自动授予无障碍、通知使用权与使用统计权限。
   - 开启开发者选项 → 连 Wi-Fi → 开无线调试 → 点「使用配对码配对」→ 直接下拉通知栏填 6 位码（切回 App 会关闭弹窗）。
5. **通知使用权 & 使用情况访问** — 解锁低功耗事件订阅流（微信/银行/订单/媒体/应用时长）。

## 配套版本与协议

- **phone-use 0.6.0** 需要 Akashic Shell 0.5.0+（事件订阅需要 0.6.0+，正则过滤需要 0.7.1+，**前台主屏操控与全权限引导需要 0.8.0+**）；`/api/phone/apk` 下发仓库内的 `akashic-shell-v0.8.0.apk`。
- **连接身份**：注册时服务端在 `welcome` 里下发 `connection_id`，端侧回传均校验它；旧连接迟到回传返回 409。
- **结果不明不重放**：发送后断连或超时报告“结果不确定，可能已执行”，不自动重试；模型应先 `phone_observe` 核实。
- **收尾归属**：旧 Turn 闭合时若设备已被新 Turn 占用，不发送 `finish`。

## 验证命令

```sh
PYTHONPATH=/path/to/akashic-agent pytest -q tests/
```

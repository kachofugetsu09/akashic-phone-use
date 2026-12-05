---
name: phone-use
description: 连接并在后台虚拟屏幕（VirtualDisplay）或亮屏前台主屏中操作用户的 Android 手机应用。当用户在手机端或桌面端要求操作手机上的 App（如微信、小红书、美团、闹钟、系统设置等）、读取手机屏幕内容、或提到"phoneuse""操作我的手机""在手机上打开""操控前台"时使用。
---

# Phone Use（Android 端侧前后台双模控制）

`phone-use` 插件通过 `akashic-android-shell` 控制用户的 Android 手机，同时支持**后台独立虚拟屏**与**亮屏前台主屏**两种模式，以及 `phone_shell`、`phone_file` 和低功耗事件订阅。

为了保护对话的 Prompt Cache（前缀缓存），手机在线状态绝不写进系统提示词或 `channel.origin`，`phone-use` 工具组也**不在常驻工具 schema 中**。

## 1. 解锁与标准调用链路

需要操作或检查手机时，严格按以下顺序执行：

1. **按需加载工具组**：
   调用 `load_tools`，传入插件工具目录中 `phone-use` 的准确 ID（如 `{"plugin": "phone-use@release"}`、`{"plugin": "phone-use@github"}` 或 `{"plugin": "phone-use@local"}`），获取完整工具 schema。
2. **拉取在线手机列表（`phone_devices`）**：
   调用 `tool_call(name="phone_devices", arguments={})` 查看当前连入的手机、运行模式、主屏亮屏/锁屏状态与**已装应用清单**：
   - 如果 `0 devices online`，直接如实告诉用户手机端 `Akashic Shell` 当前未连接或未开启手机控制，不要盲目重试。
   - 只有 1 台手机在线时，后续调用可以省略 `device_id`；多台同时在线必须显式传入。
   - 清单里的显示名就是 `launch_app` 的 `app` 参数，不需要知道包名。用户说的应用不在清单里，就如实说没装，不要猜包名。
3. **选择目标屏幕并观察/操作**：
   - `display` 参数支持 `"auto"`（默认）、`"background"`、`"foreground"`：
     - **已开启后台虚拟屏（`mode=virtual_display`）**：省略 `display` 或传 `"auto"` 时**默认走后台虚拟屏**（不打扰主屏）；需要直接操控主屏前台时显式传 `display="foreground"`。
     - **未开启后台虚拟屏（`mode=accessibility_only`）**：省略 `display` 或传 `"auto"` 时**自动走前台主屏**（纯无障碍即可点击、输入、滚动、启动应用、截屏和按系统导航键）。
     - 显式传 `display="background"` 但虚拟屏未就绪时直接报错，绝不静默切前台。
   - 每次 `phone_action` 都会等界面稳定后自动返回最新快照，**不需要**在动作后再调 `phone_observe`，也不需要插 `wait`。

## 2. 前后台双模准则

### 什么时候走后台（默认）
- 手机已配对无线调试（`default_target=background`）时的常规查数据、刷信息、点按钮、后台打开 App 全部走默认后台，不打扰用户当前使用。
- **借用主屏后台任务**：目标应用已在主屏最近任务里但未显示时，Shell 会自动借到后台屏并在收尾时归还。
- **主屏正在用（`PHONE_APP_IN_USE`）**：目标应用正显示在主屏时，后台不抢；可告知用户，或若用户允许/要求操控当前页面则改传 `display="foreground"`。

### 什么时候显式传 `display="foreground"`
- 用户明确说“帮我点一下我现在屏幕上的东西 / 操控前台 / 在主屏打开”。
- 某些应用在虚拟屏内兼容性受限（如触发主屏指纹弹窗认证后直接在主屏续跑），且用户同意在前台继续。
- **前台硬约束**：
  - **必须亮屏解锁**：主屏息屏报 `PHONE_SCREEN_OFF`，锁屏动作报 `PHONE_SCREEN_LOCKED`；绝不偷偷点亮屏幕或绕过锁屏。如遇熄屏/锁屏直接如实告知用户。
  - **系统导航键**：前台模式 `press_key` 额外支持 `HOME`、`RECENTS`、`NOTIFICATIONS`、`QUICK_SETTINGS`（后台屏仅支持应用内按键）。
  - **用户急停**：前台操控时主屏顶部会显示带「停止」按钮的悬浮胶囊；如果返回 `PHONE_USER_INTERRUPTED`，立刻停手并向用户确认，不要自行继续。
  - **跨屏 `@编号` 不可混用**：后台快照拿到的 `@编号` 不能传给前台（报 `PHONE_NODE_WRONG_DISPLAY`），切屏前先 `phone_observe(display=...)`。

### 读快照，不读图（最便宜的足够观察）
快照是紧凑的元素树，一行一个控件，按层级缩进，例如：

```
pixel-9 后台屏 #3 · com.eg.android.AlipayGphone · MainActivity
界面元素（target 可写 "@编号"、可见文字或 "id=资源名"；@编号跨快照有效）：
- textbox "搜索" @4 [id=search_input]
- list @7 [下方还有]
  - item "转账 · 免费转账到支付宝或银行卡" @9
- tab "我的" @15 [当前选中]
```

前台主屏快照标题会标为 `pixel-9 前台主屏 #0 [亮屏]` 或 `[已锁屏]`。

- 可点击控件已把内部文字并入名称，直接点这一行即可。
- **定位用 `target`**：`"@9"`、可见文字 `"转账"`（子串、忽略大小写）、两端加引号做精确匹配、或 `"id=search_input"`。同一屏幕内 `@编号` 跨快照有效；控件消失报 `PHONE_NODE_STALE`，按最新快照重选。
- **截图默认不附**。界面读不到控件文字或动作后界面无变化时会自动附图；仅在确实需要看视觉细节时传 `include_screenshot=true`。
- `type_text` 覆盖输入框全文并做实时回读确认，替换文本时无需先 `clear_text`；优先显式指定 `target`。

### 合并多步（`steps`）与等待（`wait_for`）
- 一次 `steps` 锁定同一块 `display`（顶层传 `display="foreground"` 会作用于全部步骤及 `wait_for` 轮询）。
- 下一步不依赖上一步结果时合并成一次调用；任一步失败即停下并返回当时界面。
- 页面加载慢或有开屏广告时优先在 `launch_app` 给 `wait_for` 填预期主界面文字，不要追点倒计时跳过按钮。
- **不要在 `steps` 里跨弹窗/切页沿用旧 `@编号`**。

### 断连与结果丢失
- 明确报告“排队超时，未发送到端侧”表示未执行；发送后断连/超时报告“结果不确定，可能已执行”，绝不自动重放，应先 `phone_devices` + `phone_observe` 核实。

### 用户授权、接管与收尾
- **按用户授权操作**：密码、验证码或支付字样本身不触发暂停或强制移交；`FLAG_SECURE` 如实报告 `CAPTURE LIMITED`。
- **后台移交与收回**：后台遇到需用户主屏确认的步骤时可用 `hand_to_user` / `resume_from_user`。
- **Turn 结束自动收尾**：对话 Turn 闭合时自动发 `finish`——释放后台虚拟屏（若创建过）并隐藏前台提示条，不会关闭用户主屏上的应用。

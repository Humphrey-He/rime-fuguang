# 浮光 · Rime 动态主题

浮光（Rime Fuguang）为 Windows 小狼毫输入法（Weasel 0.17.4+）提供 **原生卡片皮肤**、**Win32 透明动态挂件** 与 **交互音效**，支持真白、智乃及两套爱蜜莉雅主题。

- 右上角锚定追踪小狼毫候选窗（无论候选词长短，角色与宠物始终稳稳趴在右上边缘）
- Per-Monitor DPI 感知、真 Alpha 透明、完全鼠标穿透、绝不抢焦点
- 轻微呼吸微动 + 自然随机眨眼（含偶尔双眨眼）
- 修改 `config.json` 后自动热重载，无需重启挂件

运行挂件前，在项目目录执行 `python -m pip install -r requirements.txt`。

## 目录说明

- `overlay.py`：核心 Win32 透明挂件守护程序（支持右键托盘菜单暂停/开关动效/重载/退出）
- `config.json`：位置微调、缩放比例、呼吸幅度与眨眼频率配置
- `assets/mashiro_cutout.png`：椎名真白 + 小猫透明 PNG 主挂件
- `assets/frames/`：睁眼 / 半闭眼 / 闭眼三帧动画素材
- `启动真白挂件(静默后台).vbs`：双击无黑框静默启动（托盘区会出现图标）
- `调试启动真白挂件.bat`：带控制台日志启动，方便排查窗口捕捉或微调参数
- `停止真白挂件.bat`：一键结束后台挂件进程
- `切换开机自启.bat`：一键开启或取消 Windows 开机自启
- `weasel.custom.yaml.bak`：仅本机保留的早期小狼毫配置备份，不进入版本控制

## 常用微调（编辑 `config.json` 即时生效）

- `scale`：挂件整体缩放比例（各主题默认值不同，可从当前值少量调整）
- `offset_x`：水平偏移（正数向右移，负数向左移）
- `offset_y`：垂直偏移（正数向下压入候选框顶部，负数向上抬起）
- `animation.breathing.scale_y_amp` / `shift_y_px`：呼吸幅度
- `animation.blinking.min_interval_sec` / `max_interval_sec`：眨眼间隔（秒）

挂件拒绝超出安全范围的配置：`scale` 必须为 `0.10`–`1.50`，呼吸帧数最多为 48；主题缓存和单帧画布也有像素/内存上限。无效的热重载会保留上一份有效配置。

## 隐私与生命周期

挂件运行期间安装 Windows 低级键盘钩子，因此系统会把按键事件回调给挂件。挂件只读取虚拟键码：候选窗可见或刚关闭的 140 毫秒内，用按键类别驱动音效、流速和动画；`Ctrl+Alt+M` 静音组合键在全局检查。流速时间戳只在内存短期保留，项目不读取输入文本、不记录按键序列到磁盘，也没有网络发送代码。退出时卸载键盘钩子并释放音频流；系统睡眠时暂时卸载，恢复后重新注册。睡眠/恢复的自动化测试模拟 Windows 消息，不会让电脑实际睡眠。

## 安全安装与切换

运行 `python scripts/apply_theme.py chino_cafe` 安装或更新主题。脚本只修改项目管理的样式键及四套主题色板中的对应键，保留其他 Rime 配置与注释；每次修改前在 Rime 用户目录的 `weasel_skin_backups/` 创建独立 YAML 备份。单个文件使用临时文件原子替换，部署失败时尝试恢复并重新部署；发生并发编辑或恢复部署失败时会输出警告。已有的 `weasel.custom.yaml.bak` 仅是早期历史备份。

安装同时复制 Lua 插件和主题索引到 Rime 用户目录；插件通过 Rime API 获取该目录，移动项目后重新运行安装命令即可。输入 `/skin` 或 `/skinswi` 切换皮肤时，请先启动挂件。请求通过临时文件重命名提交；无效主题或写入失败会显示候选栏提示，后台部署失败会显示托盘通知，并在两分钟内的切换菜单显示错误。连续请求串行处理。

测试：`python -m pip install -r requirements-dev.txt`，然后执行 `python -m unittest discover -s tests -v`。Lua 测试使用独立运行时模拟 Rime API，不代替真实输入框交互验收。

## 协议

项目代码采用 [Apache License 2.0](LICENSE)。

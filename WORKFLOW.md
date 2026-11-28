# 小狼毫输入法皮肤 & 动态挂件标准化制作 SOP（可复用资产）

本工作流已固化为「**声明式主题配置 + 自动化抠图/眨眼帧流水线 + 一键应用部署 + 原生 Win32 透明挂件守护进程**」，后续制作任何新角色皮肤都可直接复用。

---

## 资产目录结构

```text
weasel-mashiro-skin/
├── themes/
│   └── mashiro_light/
│       └── theme.json            # 声明式主题清单（色板 + 布局 + 挂件坐标与动效参数）
├── assets/
│   ├── raw/                      # 原图与目标效果图
│   ├── models/                   # 本地 ONNX 抠图模型（u2netp.onnx / 可升级 isnet-anime.onnx）
│   ├── mashiro_cutout.png        # 静态主挂件（透明 PNG）
│   └── frames/                   # 睁眼 / 半闭眼 / 闭眼三帧动画素材
├── scripts/
│   ├── make_assets.py            # 步骤 1：AI 抠图 + 去白边 + 眨眼三帧合成 + 预览校验图
│   └── apply_theme.py            # 步骤 2：根据 theme.json 生成 weasel.custom.yaml、缩略图并热部署
├── preview/                      # 视觉质检图（深色棋盘格 / 模拟候选框 / 2x 眨眼对比条）
├── overlay.py                    # 步骤 3：原生 Win32 透明挂件引擎（右上锚定/呼吸/眨眼/热重载）
├── config.json                   # 当前生效的挂件运行参数（支持修改即刻生效）
├── 启动真白挂件(静默后台).vbs      # 生产启动（无黑框，托盘常驻）
├── 调试启动真白挂件.bat            # 调试启动（输出窗口检测日志）
├── 停止真白挂件.bat                # 一键停止后台挂件
└── 切换开机自启.bat                # 一键开启/关闭 Windows 开机自启
```

---

## 复用流程：如何快速制作下一套新角色皮肤？

1. **准备素材**：
   - 将新角色原图放到 `assets/raw/`，新建主题目录 `themes/<新主题名>/theme.json`（复制 `mashiro_light/theme.json` 修改色值与名称）。
2. **生成透明挂件与眨眼帧**：
   - 调整 `scripts/make_assets.py` 中的裁切框与双眼坐标（可先生成坐标网格定位），运行：
     ```bash
     python scripts/make_assets.py
     ```
   - 检查 `preview/` 下的三张质检图：
     - `cutout_dark_check.png`：确认在深色背景下无白边/杂物。
     - `blink_frames_check.png`：确认睁眼 → 半闭 → 闭眼过渡自然无重影。
     - `weasel_mockup.png`：确认挂件与卡片色板、比例和谐。
3. **一键套用主题并部署小狼毫**：
   ```bash
   python scripts/apply_theme.py themes/<新主题名>/theme.json
   ```
   脚本会备份并合并 `weasel.custom.yaml` 中项目管理的键，保留其他配置和注释；原子写入主题索引、Lua 插件及预览，检查 `WeaselDeployer /deploy` 结果，失败时回滚。成功后更新 `config.json`（运行中的挂件会验证并热重载新皮肤）。备份位于 Rime 用户目录的 `weasel_skin_backups/`。
4. **实机打字微调**：
   - 任意输入框打字，观察挂件贴合度；直接编辑 `config.json` 中的 `scale` / `offset_x` / `offset_y` / `breathing` / `blinking`，保存后 **1 秒内实时生效**，无需重启挂件。

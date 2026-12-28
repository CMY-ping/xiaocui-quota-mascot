# 小翠额度看板娘（合规版 / Independent Edition）

一个独立第三方的 Windows 桌面额度可视化挂件：左键点击原创虚拟角色查看额度面板，数据完全来自**用户自行配置的本地 JSON 文件或自建 HTTP(S) 接口**。

> **独立声明**：本项目由 `CMY-ping` 个人开发维护，与腾讯、WorkBuddy 及任何平台官方无隶属、认证或授权关系。名称与图标不含官方品牌元素，亦不调用任何客户端私有接口。

## 效果预览

安装并启动后，桌面上会出现一个可拖动的小猫挂件；**左键点击角色弹出额度面板**，数据来自你自己配置的本地 JSON 文件或自建 HTTP(S) 接口。下图为程序实际渲染输出（当前使用示例数据，故面板顶部固定显示「示例数据 · 非真实额度」警示条）：

![小翠额度看板娘运行效果](docs/images/preview-main.png)

面板支持折叠 / 展开「更多明细」，并按数据源状态切换低额告警与错误提示：

![面板四种状态](docs/images/preview-states.png)

角色 v9 定稿帧与原创猫耳徽章图标（不含第三方参考图或官方素材）：

![角色成品帧与原创图标](docs/images/showcase-frames.png)

> 图示数值均为示例数据，仅用于展示排版与交互；替换为自己的数据源后即显示真实内容。

## 与常驻版的区别

| 维度 | 常驻挂件版（本机自用） | 本合规版 |
| --- | --- | --- |
| 额度数据来源 | 客户端本地私有 WBIPC 桥 + 自动签到 | 用户自配单个本地 JSON 文件 / 自建 HTTP GET 接口 |
| 启动方式 | 后台守护常驻 + 开机自启 + 客户端卡片开关 | 用户手动运行 `mascot.py`，无守护、无自启 |
| 系统改动 | HKCU Run、计划任务 COM、读客户端 `settings.json` | **零**：不写注册表、不建计划任务、不检测客户端进程 |
| 示例数据 | 演示态数据 | `sample-quota.json` 带 `_demo=true`，面板固定显示「示例数据 · 非真实额度」 |
| 拟人化提示 | 无 | 首次启动显著提示虚拟角色属性 + 每 2 小时休息提醒 |

## 安装与运行

需要 Windows 10/11 x64、Python 3.9+ 与 Pillow：

```bash
pip install pillow
cp config.example.json config.json
# 编辑 config.json 指向你的数据文件，或保留默认示例先预览效果
python scripts/mascot.py --check    # 校验配置与数据
pythonw scripts/mascot.py           # 启动挂件（无控制台）
```

### 交互

- **左键点击角色**：展开/收起面板；面板内可点「更多明细」「刷新」
- **左键拖动**：移动挂件位置，自动保存到 `state.json`
- **右键菜单**：立即刷新额度 / 编辑数据源配置 / 重置位置 / 退出

### HTTP 数据源示例

```json
{
  "source": "http",
  "url": "http://127.0.0.1:8765/my-quota",
  "timeout": 8,
  "fields": {"available": "available", "used": "used"}
}
```

程序仅发起一次无凭证的 `GET` 请求，不接受 `file://` 或重定向到本地敏感文件的配置；响应上限 256 KB。

## 数据源字段契约

见 `SKILL.md`「数据契约」一节与 `data/sample-quota.json`。支持自定义字段映射、`available/used` 自动推算 `ratio`、嵌套 `summary` 对象。

## 目录结构

```
xiaocui-quota-mascot/
├─ .codebuddy-plugin/plugin.json   # 插件清单（无 icon 字段，符合 schema）
├─ ai.workbuddy/assets/            # 原创猫耳徽章 icon.svg + icon.png
├─ assets/                         # 预烘焙角色帧 frames.bin/json + ui/avatar_calm.png
├─ config.example.json             # 配置模板
├─ data/sample-quota.json          # 示例数据（_demo=true）
├─ scripts/
│  ├─ mascot.py                    # 独立挂件主程序
│  ├─ datasource.py                # 用户自配数据源读取与归一化
│  └─ panel_worker.py              # 面板离线合成
├─ docs/
│  ├─ COMPLIANCE.md                # 公约逐条对照与提交材料
│  └─ images/                      # 运行态效果图、面板状态图、角色成品帧图
├─ SKILL.md
└─ LICENSE                         # MIT
```

## 合规与素材说明

- 代码与 `icon.svg` / `icon.png` 为原创，采用 MIT 许可；预烘焙角色帧由本项目的本地绘制流程生成，**不包含任何第三方参考图、官方立绘或版权素材**。如任何素材涉及第三方权利，请通过 Issues 反馈，将立即下架处理。
- 权限与数据用途、运行条件、测试方式、AI 拟人化提示详见 `docs/COMPLIANCE.md`。
- 已知限制：仅支持 Windows；角色帧按 176px 固定尺寸预烘焙，不随系统 DPI 缩放；数据源需由用户自行维护与提供。

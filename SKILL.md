---
name: xiaocui-quota-mascot
description: 当用户想「启动/关闭小翠额度看板娘」「配置额度数据源」「查看桌面额度挂件状态」「修改额度面板数值」时使用。独立第三方 Windows 桌面额度可视化挂件，读取用户自行配置的本地 JSON 文件或自建 HTTP 接口，不含任何平台私有接口调用或后台常驻进程。
---

# 小翠额度看板娘（合规版）

独立第三方桌面额度可视化挂件。以原创虚拟角色和扁平面板展示**用户自己提供的额度数据**，不接入、不读取、不调用任何平台私有接口与凭证。

> **主体与身份声明**：本资产由个人开发者 `CMY-ping` 独立开发与维护，与腾讯、WorkBuddy 或任何平台官方无隶属、认证、授权或合作关系。名称中的「小翠」为本开发者原创角色称呼，不含官方品牌标识。

## 适用场景与触发词

- 「开启/启动/关闭小翠额度看板娘」
- 「配置额度数据源 / 改额度文件路径 / 改自建接口地址」
- 「查看小翠额度挂件状态 / 刷新额度」
- 需要把本地或自建服务的额度、点数、预算余量以桌面挂件形式可视化时

## 运行条件（使用前须知）

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11（x64，依赖 Win32 分层窗口） |
| Python | 3.9+，且已安装 Pillow（仅面板合成子进程需要） |
| 数据源 | 用户自行准备一个本地 JSON 文件，或提供一个返回 JSON 的自建 HTTP(S) GET 接口 |
| 权限与副作用 | **无**：不写注册表、不创建计划任务、不安装后台守护、不读取客户端进程或凭证；仅读写本目录内 `config.json`、`state.json`、`mascot.log`、`_runtime/` |
| 费用 | 免费、开源（MIT）；自建接口如产生费用由用户自行承担 |

## 快速开始

1. 复制 `config.example.json` 为 `config.json`，修改 `source`：
   - `file`：把 `path` 指向你的 JSON 文件（相对路径以本目录为基准）；
   - `http`：把 `url` 指向你的自建 GET 接口（仅 `http`/`https`，不携带 Cookie 或鉴权头）。
2. 校验配置与数据：`python scripts/mascot.py --check`。
3. 启动挂件：`python scripts/mascot.py`（或 `pythonw scripts/mascot.py` 无控制台）。
4. 左键点击角色弹出面板；左键拖动调整位置；右键菜单可「立即刷新额度 / 编辑数据源配置 / 重置位置 / 退出」。

默认附带的 `data/sample-quota.json` 为**示例数据**，面板顶部会固定显示「示例数据 · 非真实额度」警示条，请勿将其当作真实额度使用。

## 数据契约

程序只读取以下字段，其余字段一律忽略；支持顶层或 `summary` 子对象：

```json
{
  "available": 913.23,
  "used": 766.77,
  "ratio": 54.4,
  "dailyRate": 27.38,
  "packageName": "自有套餐",
  "isPaid": false,
  "next": {"credits": 13.23, "expireAtLocal": "2027/01/18 18:29:06", "daysRemaining": 22}
}
```

- `ratio` 省略时按 `available / (available + used) × 100` 计算；
- `available`、`used`、`ratio` 三者全缺则如实显示读取失败，不伪造数值；
- 字段名不一致时可在 `config.json` 的 `fields` 中映射；
- 数据文件上限 256 KB，仅解析 UTF-8 JSON。

## AI 拟人化与合规提示

依据《WorkBuddy 开放平台开发者公约》2.4.4：本挂件是**本地虚拟角色可视化组件**，不提供 AI 对话、情感陪伴或真人服务。首次启动会显著提示上述属性；连续运行每超过 2 小时弹出一次休息提醒。

## 文件与维护

- `scripts/mascot.py`：独立挂件主程序（窗口、交互、位置）
- `scripts/datasource.py`：用户自配数据源读取与归一化（纯标准库）
- `scripts/panel_worker.py`：面板离线合成（Pillow）
- `ai.workbuddy/assets/icon.svg|png`：原创卡通徽章，非系统控件造型
- `docs/COMPLIANCE.md`：公约逐条对照、数据用途与提交材料

反馈渠道：项目 Issues（https://github.com/CMY-ping/workbuddy-xiaocui/issues）或开放平台官方反馈渠道。

# nano-banana-vertex (`nb3`)

**零第三方依赖**的 Google Cloud Vertex AI **Nano Banana 3 (`gemini-nano-banana-3`)** 命令行出图工具与 **Agent Skill** 双形态开源仓库。

直接复用本机 `gcloud` 的 **Application Default Credentials (ADC)** 消费 Google Cloud / Vertex AI 额度，无需申请或落盘静态 API Key。

## 30 秒速览（直接复制运行）

```bash
# 1. 免安装直接通过 GitHub 运行（给别人或换电脑用）
uvx --from git+https://github.com/hakityc/nano-banana-vertex nb3 doctor

# 2. 其他人一键安装为 AI Agent Skill
npx skills add hakityc/nano-banana-vertex

# 3. 本机日常出图（先用 doctor 检查 gcloud / ADC / 结算 / API）
nb3 config set --project YOUR_PROJECT_ID
nb3 doctor --fix
nb3 gen --prompt "生成一张竖版文化市集海报，暖白纸底，深蓝和砖红双色，标题写‘周末旧物市集’。" --size 3:4 --out market.png
```

## 核心特性

* **零第三方依赖**：纯 Python 3.10+ 标准库实现，装好 Python 3 和 `gcloud` 即可直接运行。
* **安全优先**：
  * 运行时通过 `gcloud auth application-default print-access-token --quiet` 临时获取令牌，不落盘密钥；
  * 使用 `add_unredirected_header` 防止重定向泄漏 `Authorization` 与 `x-goog-user-project`；
  * 错误信息自动脱敏 token；
  * 校验返回 PNG 文件头与 `IHDR` 实际像素尺寸，自动跳过 `thought` 块；
  * 默认严格防覆盖（`open("xb")` 原子写盘 + 拒绝符号链接），也支持 `--auto-rename` 自动编号。
* **一键环境体检（`doctor`）**：自动检查 `gcloud`、项目 ID、CLI 登录与 ADC 登录状态、Quota Project、Billing 结算状态以及 `aiplatform.googleapis.com`，并支持 `--fix` 一键开启 API。
* **双形态复用**：既可作为常规 CLI（`nb3` / `uvx` / `pipx`）给人和脚本用，又在仓库根目录内置开放标准 `SKILL.md`，可直接挂载给 Antigravity、Claude Code、Cursor、Codex 等 AI Agent 使用。

---

## 快速开始

### 方式 A：作为 CLI 工具安装使用

```bash
# 免安装直接通过 uvx 运行（推荐）
uvx --from git+https://github.com/hakityc/nano-banana-vertex nb3 doctor

# 或全局安装为本地命令 `nb3`
uv tool install git+https://github.com/hakityc/nano-banana-vertex
# 也可使用 pipx / pip：
# pipx install git+https://github.com/hakityc/nano-banana-vertex
```

也可以克隆仓库后免安装直接运行：

```bash
python3 scripts/nano_banana_3.py --help
```

### 方式 B：作为 Agent Skill 复用（Antigravity / Claude Code / Cursor 等）

仓库根目录内置了开放标准 `SKILL.md` 与零依赖 `scripts/nano_banana_3.py`，可通过 Skill 包管理器或软链直接启用（无需 `pip install`）：

```bash
# 使用 skills CLI 一键安装到支持的 AI Agent
npx skills add hakityc/nano-banana-vertex

# 或手动软链到 Antigravity 全局 Skills 目录
git clone https://github.com/hakityc/nano-banana-vertex.git
ln -s "$(pwd)/nano-banana-vertex" ~/.gemini/config/skills/nano-banana-vertex
```

---

## 使用示例

### 1. 环境体检与默认项目配置

```bash
# 登录 ADC（脚本出图使用）
gcloud auth application-default login

# 保存默认项目 ID（之后可省略 --project）
nb3 config set --project YOUR_PROJECT_ID

# 检查 gcloud / ADC / quota project / billing / Vertex AI API
nb3 doctor
# 如未开启 aiplatform.googleapis.com，可加 --fix 自动开启
nb3 doctor --fix
```

### 2. 本地 Dry-Run 校验（不登录、不联网）

```bash
nb3 gen \
  --project YOUR_PROJECT_ID \
  --prompt "生成一张竖版文化市集海报，暖白纸底，深蓝和砖红双色，标题写‘周末旧物市集’。" \
  --size 3:4 \
  --out market.png \
  --dry-run
```

### 3. 正式出图

```bash
# 短提示词（已配置默认项目后可省略 --project）
nb3 gen --prompt "生成一张竖版文化市集海报，暖白纸底，深蓝和砖红双色，标题写‘周末旧物市集’。" --size 864x1152 --out market.png

# 长提示词（推荐 UTF-8 文件）
nb3 gen --prompt-file prompt.txt --size 16:9 --out banner.png

# 也完全兼容原脚本直传参数的用法
python3 scripts/nano_banana_3.py --project YOUR_PROJECT_ID --prompt-file prompt.txt --size 864x1152 --out poster.png
```

* 尺寸默认 `864x1152`，支持 `WIDTHxHEIGHT` 以及快捷预设：`3:4`（`864x1152`）、`4:3`（`1152x864`）、`16:9`（`1280x720`）。
* 项目 ID 自动解析优先级：`--project` > `NB3_PROJECT` > `GOOGLE_CLOUD_PROJECT` > `~/.config/nano-banana-vertex/config.json` > `gcloud config get-value project`。

---

## 语义化退出码（方便脚本与 Agent 自动排障）

| 退出码 | 含义 |
| :--- | :--- |
| `0` | 执行成功 |
| `1` | 通用运行时错误 |
| `2` | 参数校验失败 / 缺少项目 ID 或提示词 |
| `3` | 未找到 `gcloud` 或 ADC 鉴权失败 |
| `4` | 结算/API/IAM/Quota Project 预检失败或 HTTP 403 |
| `5` | 目标 `--out` 文件已存在（防覆盖保护） |
| `6` | 网络异常、HTTP 429/5xx 或返回 PNG 校验失败 |

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT

# 拉片分析法 · Lapian Analysis

把任何一条视频拆到**时间码级别**，得出「第几秒做了什么 → 为什么有效 → 我该怎么拍」。

不是写影评。是给创作者用的拆解工具，也是给 AI Agent 用的技能包。

---

## 它解决什么问题

看完一条爆款，感觉"学到了"，自己拍还是不行。因为记忆里只有"感觉不错"，没有结构。

拉片分析法把感觉拆成可复制的部件：

- **11 个分析维度**：选题、钩子、结构、时间轴、镜头剪辑、声音字幕、人物吸引力、产品宣传、评论互动、对标解释、可迁移拍法
- **6 步固定流程**：收素材 → 探测切片 → 转写 → 建逐段表 → 找对照 → 出可执行方案
- **带时间码的证据**：每个判断都落到「0.0–2.4s 产品怼脸特写，无标题卡，口播第一句报型号」，没有时间码的判断视同猜测

## 快速开始

```bash
# 1. 装依赖
pip install faster-whisper numpy pillow
# 另需 ffmpeg / ffprobe 在 PATH

# 2. 自检
python scripts/probe.py --selftest
# → SELFTEST OK

# 3. 切片 + 抽帧 + 联系表
python scripts/probe.py "your-video.mp4"
# → your-video_lapian/probe.json, shots.json, frames/, contact-001.jpg ...

# 4. 转写
python scripts/transcribe.py "your-video.mp4"
# → .srt / .txt / .json / .cuts.json
```

跑完你会得到：

- `shots.json` — 每个镜头的起止时间和时长
- `contact-001.jpg` — 16 宫格联系表，带镜号和时间角标，**一屏看 16 个镜头**
- `.srt` — 带时间码的口播文本

这三样齐了，剩下的「建表 + 判断」就是人的活，也是这套方法论的价值所在。

实测：4 分 28 秒 1080p30 素材，切片抽帧 19 秒出 60 镜，转写 127 秒出 173 段。

## 目录

```
.
├── SKILL.md                      技能入口（给 AI Agent 读）
├── README.md                     本文件
├── references/
│   ├── 01-分析框架.md             11 维度逐个「看什么 / 怎么记 / 怎么判断」+ 常见误判
│   ├── 02-环境与命令.md           依赖、命令、踩坑、降级方案、省 token 技巧
│   └── 03-报告模板.md             12 节报告骨架，复制即可填
└── scripts/
    ├── probe.py                  场景切片 + 抽帧 + 联系表，带 --selftest
    └── transcribe.py             faster-whisper 转写，出 srt / txt / json / cuts
```

## 当作 AI Agent 技能用

`SKILL.md` 是标准的 Agent Skill 入口（带 YAML frontmatter）。放进任意支持技能自动发现的目录即可：

| Agent | 技能目录 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.codex/skills/` |
| WorkBuddy / CodeBuddy | `~/.workbuddy/skills/` 或 `.codebuddy/skills/` |
| Cursor 等 | `~/.agents/skills/` |

多个 Agent 共用时别复制多份，用目录链接指向同一实体：

```bash
# macOS / Linux
ln -s ~/skills/lapian-analysis ~/.claude/skills/lapian-analysis

# Windows
New-Item -ItemType Junction -Path "$env:USERPROFILE\.codex\skills\lapian-analysis" -Target "D:\skills\lapian-analysis"
```

装好后对 Agent 说「拉片，拆一下这条视频：<链接>」即可触发。

## 三条硬原则

1. **证据必须带时间码。** 没有时间码的判断是猜测。
2. **公开数据只支撑公开分析。** 播放/点赞能看，完播率、投流、成交必须来自后台。缺数据写"需后台确认"，不许编。
3. **结论必须可执行。** 每条分析后面接"所以你要拍的是……"，给不出动作的维度直接删。

## 边界

- 只做内容与互动分析，不做算法归因
- 人物身份、品牌型号不做定论，只描述可见特征
- 转载/搬运内容要标注，避免把别人的作品当成原作者的样本
- 平台登录态、验证码需使用者自行处理，本项目不做绕过

## 已知限制

- whisper small 对中文有同音错字，**必须用画面硬字幕校正**
- 画面内的包装文字靠目视识别，没有内置 OCR
- 纯色/静态测试素材的场景检测不准，真实素材才可靠
- 一镜到底检不出切点属正常，这是结论不是失败

## License

MIT

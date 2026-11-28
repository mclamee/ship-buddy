<p align="center"><img src="logo.png" width="96" alt="上线搭子"></p>

# 上线搭子 · App 提审预检脚本

两个只读的 Python 脚本，提审前在本地跑一遍，找出最常见的拒审原因。不装依赖，不联网，不改你的代码。

| 脚本 | 查什么 |
| --- | --- |
| `review_scan.py` | App Store、Google Play 和国内安卓市场（华为、小米、OPPO、vivo、应用宝）的常见拒审点：隐私清单、权限说明、账号注销、第三方登录、订阅条款、同意隐私政策前初始化 SDK、targetSdk、市场包自更新等 |
| `aigc_detect.py` | App Store 中国大陆「App 合规」AI 申报：项目用了哪家大模型、有没有 AI 功能、有没有公开分享（决定要不要做安全评估） |

支持原生 iOS / Android、Flutter、React Native / Expo、uni-app。

```bash
git clone https://github.com/mclamee/ship-buddy
python3 ship-buddy/skills/ship-buddy-lite/review_scan.py  /path/to/your/app
python3 ship-buddy/skills/ship-buddy-lite/aigc_detect.py  /path/to/your/app
```

也可以作为 Agent Skill 安装（Claude Code、Codex、Cursor 等）：

```bash
npx skills add mclamee/ship-buddy
```

装好后对 Agent 说「提审前帮我检查一下」即可。

输出是 Markdown 清单，每条带证据位置（文件:行号）、对应规则和改法，按「阻断 / 高风险 / 建议」排序。

## 2027 年 1 月 31 日：国区 App Store 的 AI 申报截止

2026 年 11 月 16 日起，App Store Connect 新增「App 合规」页。在中国大陆上架的每个 App 都要声明两件事：

1. **是否提供人工智能生成或合成内容**（AI 对话、图片视频生成、语音合成、换脸换声）。选「是」要填所用大模型或算法的备案编号和登记名称；调用别家模型的，还要上传模型方出具的授权协议，协议里要写明你是获授权方。
2. **是否需要安全评估**（用户能公开发布 AI 生成内容，或有端到端加密聊天）。选「是」要交全国互联网安全管理服务平台的通过截图和盖章报告。

已经上架的 App 要在 **2027-01-31 前**完成并通过核验，否则不能继续在中国大陆店面提供。没有 AI 也要选「否」。

各家模型厂商的授权协议入口：

| 厂商 | 怎么拿授权材料 |
| --- | --- |
| 火山引擎（豆包） | 火山方舟控制台「费用 → 合同管理」自助生成订单合同，「证明文件」下载备案说明。后付费账单次月第 4 天后才能申请 |
| 阿里云百炼（千问、万相） | 「大模型百炼合作协议备案自助申请助手」提交 |
| 百度千帆（文心） | 百度智能云「管理中心 → 合同管理」基于订单申请 |
| 硅基流动 | 企业实名后找企业微信客服填表，约 5 个工作日 |
| DeepSeek、智谱、Kimi | 没有自助入口，联系商务 |

来源：[Apple 帮助页](https://developer.apple.com/help/app-store-connect/manage-compliance-information/view-china-mainland-compliance-information)、各厂商官方文档，整理于 2026-11。以官方最新页面为准。

## 想让 Agent 帮你从头做完

脚本只负责找线索。核对证据、判断轻重、写改法、起草审核回复和申诉，这些需要判断的部分做成了两个 Agent Skill，在支付宝 SkillPay 上架：

- **App 提审预审**：提审前完整预审，被拒后定位原因、起草回复（Apple 用英文，国内市场用中文）。
- **国区 AI 合规申报助手**：告诉你两项声明选什么、该找谁要什么材料、要填什么，给厂商的申请说明和审核备注直接写好。

货架：<https://skillpay.alipay.com/public/ship-buddy>

Claude Code、Codex、Cursor、WorkBuddy 等支持 Skill 的 Agent 都能用。

## 局限

- 启发式扫描，会有误报和漏报，每条都要打开证据核对。
- 只看源码，不看构建产物、上架文案、截图和后台配置。
- 规则会变，以平台官方最新文档为准。不承诺过审，不构成法律意见。

## 许可

MIT

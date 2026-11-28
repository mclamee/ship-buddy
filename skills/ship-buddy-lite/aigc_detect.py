#!/usr/bin/env python3
"""App Store 中国大陆 AI 合规：找出项目里的大模型服务商、AI 功能和公开分享入口。只读。用法: python3 detect.py <项目根目录>"""
import os
import re
import sys

SKIP = {".git", "node_modules", "Pods", "build", ".dart_tool", ".gradle", "DerivedData", "dist", ".next",
        "vendor", "Carthage", ".symlinks", ".pub-cache", "test", "tests", "__tests__", "integration_test", "ephemeral",
        "test_driver", "tools", "scripts", "docs"}
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|<!--|\"\"\")")
EXT = {".swift", ".m", ".mm", ".kt", ".java", ".dart", ".js", ".jsx", ".ts", ".tsx", ".vue", ".py", ".go",
       ".json", ".yaml", ".yml", ".plist", ".strings", ".arb", ".xml", ".env", ".properties", ".toml"}
MAX = 800_000

# name -> (regex, domestic filed?)
PROVIDERS = {
    "火山引擎 / 豆包": (r"volces\.com|volcengine|ark\.cn-beijing|doubao|豆包|火山引擎", True),
    "阿里云百炼 / 千问 / 万相": (r"dashscope|bailian|qwen|tongyi|通义|千问|万相", True),
    "DeepSeek": (r"api\.deepseek\.com|deepseek", True),
    "智谱 / GLM": (r"bigmodel\.cn|zhipu|chatglm|\bglm-\d|智谱", True),
    "百度千帆 / 文心": (r"qianfan|baidubce|wenxin|ernie-|文心", True),
    "腾讯混元": (r"hunyuan|混元", True),
    "Kimi / 月之暗面": (r"moonshot|kimi-|月之暗面", True),
    "MiniMax": (r"minimax", True),
    "硅基流动（聚合平台）": (r"siliconflow|硅基流动", True),
    "OpenAI": (r"api\.openai\.com|from openai|openai\.(OpenAI|Client)|['\"]gpt-(4|5)|chatgpt|dall-?e", False),
    "Anthropic / Claude": (r"api\.anthropic\.com|anthropic[-_.]?sdk|@anthropic-ai|claude-(3|4|opus|sonnet|haiku)|Anthropic Claude", False),
    "Google Gemini": (r"generativelanguage\.googleapis|google_generative_ai|@google/generative-ai|['\"]gemini-\d", False),
    "OpenRouter 等境外聚合": (r"openrouter\.ai|together\.ai|fireworks\.ai|groq\.com", False),
}
FEATURES = {
    "AI 对话 / 聊天": r"chat/completions|ChatCompletion|messages\.create|AI助手|AI 助手|ai_chat|chatbot|智能对话",
    "图片生成": r"images/generations|text2image|txt2img|文生图|image_generation|生成图片|AI绘画|AI 绘画",
    "视频生成": r"video_generation|text2video|文生视频|生成视频|seedance|kling|可灵",
    "语音合成 / 换声": r"text-to-speech|flutter_tts|TtsService|AVSpeechSynthesizer|语音合成|voice_clone|声音克隆|变声",
    "换脸 / 人像编辑": r"face_swap|faceswap|换脸|人像生成|AI写真",
}
SHARE = r"发布到|广场|社区|community_feed|share_to_square|is_public|isPublic|is_private|评论区|postComment|createPost|publishPost"
CONSENT = r"AI生成|AI 生成|由AI|由 AI|人工智能生成|AI-generated|aigc"


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
        for f in files:
            if os.path.splitext(f)[1] in EXT and not re.search(r"\.(min|bundle|module)\.js$|\.g\.dart$|lock", f):
                p = os.path.join(d, f)
                try:
                    if os.path.getsize(p) <= MAX:
                        yield p
                except OSError:
                    pass


def main(root):
    root = os.path.abspath(root)
    hits = {k: [] for k in list(PROVIDERS) + list(FEATURES) + ["share", "label"]}
    for p in walk(root):
        try:
            text = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        rel = os.path.relpath(p, root)
        for i, line in enumerate(text.splitlines(), 1):
            if len(line) > 600 or COMMENT.match(line):
                continue
            for name, (pat, _) in PROVIDERS.items():
                if len(hits[name]) < 3 and re.search(pat, line, re.I):
                    hits[name].append(f"{rel}:{i}")
            for name, pat in FEATURES.items():
                if len(hits[name]) < 3 and re.search(pat, line, re.I):
                    hits[name].append(f"{rel}:{i}")
            if len(hits["share"]) < 3 and re.search(SHARE, line, re.I):
                hits["share"].append(f"{rel}:{i}")
            if len(hits["label"]) < 3 and re.search(CONSENT, line, re.I):
                hits["label"].append(f"{rel}:{i}")

    print(f"# 中国大陆 AI 合规扫描\n\n项目：`{root}`\n")
    print("> 只读，启发式。客户端常经由自己的后端调用模型，这里扫不到不代表没有，务必向开发者确认。\n")
    print("## 大模型服务商\n")
    found = [(n, PROVIDERS[n][1], hits[n]) for n in PROVIDERS if hits[n]]
    if not found:
        print("未在客户端代码和配置里发现。请确认后端调用的是哪家模型。\n")
    for name, filed, ev in found:
        tag = "国内已备案厂商" if filed else "**境外模型，无国内备案**"
        print(f"- {name}（{tag}）— {', '.join(ev)}")
    print("\n## AI 功能\n")
    feats = [(n, hits[n]) for n in FEATURES if hits[n]]
    for name, ev in feats:
        print(f"- {name} — {', '.join(ev)}")
    if not feats:
        print("未发现明显的 AI 功能关键词。")
    print("\n## 公开分享 / 社区入口（决定安全评估选是否）\n")
    print(f"- {', '.join(hits['share'])}" if hits["share"] else "未发现。")
    print("\n## AI 生成内容标识\n")
    print(f"- {', '.join(hits['label'])}" if hits["label"] else "未发现「AI 生成」标识文案。《人工智能生成合成内容标识办法》要求显式标识。")
    print("\n## 初判\n")
    if any(not f for _, f, _ in found):
        if any(f for _, f, _ in found):
            print("- 同时发现国内和境外模型：多半是按地区分别接入。核对中国大陆版本实际调用的是哪一家（看地区配置、构建 flavor、后端路由），只要中国大陆版本只用国内已备案模型即可。")
        else:
            print("- 只发现境外模型：中国大陆版本需换用已备案模型，或关闭对应 AI 功能后选「否」。")
    if found or feats:
        print("- 「人工智能生成或合成内容」很可能要选「是」，需要备案号和授权文件。")
    else:
        print("- 若后端也没有调用大模型，「人工智能生成或合成内容」可选「否」。")
    print("- 「安全评估」：只有当用户能把 AI 生成内容公开发布或分享给他人时才选「是」，请人工核对上面的入口。")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])

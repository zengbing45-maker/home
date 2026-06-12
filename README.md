# home

## Cursor 模型修复（GPT 无法访问时）

当 GPT 网页和 Cursor 里的 GPT 模型都不可用时，通常是网络/地区限制，不是 Cursor 设置问题。

在本机终端运行（先完全退出 Cursor）：

```bash
python3 scripts/fix-cursor-models.py
```

脚本会自动：

- 检测 `chatgpt.com` / `api.openai.com` / `cursor.com` 连通性
- 将默认模型切换为 `composer-2.5`（非 GPT）
- 开启 HTTP/1.1 兼容模式
- 备份并修补 Cursor 本地 `state.vscdb` 中的 GPT 模型引用

脚本无法绕过防火墙。若 GPT 被墙，需要先解决海外网络，或继续使用 Composer / Claude。

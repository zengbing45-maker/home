#!/usr/bin/env python3
"""Diagnose why Google / GPT / other foreign sites may be unreachable."""

from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

TARGETS = [
    ("Google", "https://www.google.com"),
    ("Baidu", "https://www.baidu.com"),
    ("ChatGPT", "https://chatgpt.com"),
    ("OpenAI API", "https://api.openai.com"),
    ("Cursor", "https://cursor.com"),
    ("Cloudflare DNS", "https://1.1.1.1"),
]

DNS_HOSTS = ["google.com", "chatgpt.com", "openai.com", "baidu.com"]


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


def run_cmd(command: list[str]) -> str:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=8,
        )
        output = (completed.stdout or completed.stderr).strip()
        return output or f"exit {completed.returncode}"
    except Exception as exc:  # noqa: BLE001
        return str(exc)


def check_url(name: str, url: str) -> CheckResult:
    request = urllib.request.Request(url, method="GET")
    request.add_header("User-Agent", "network-check/1.0")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return CheckResult(name, True, f"HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        return CheckResult(name, False, f"HTTP {exc.code}")
    except Exception as exc:  # noqa: BLE001
        lowered = str(exc).lower()
        if "timed out" in lowered:
            return CheckResult(name, False, "Timeout (可能被墙/路由不通)")
        if "name or service not known" in lowered or "nodename nor servname" in lowered:
            return CheckResult(name, False, "DNS 解析失败")
        if "connection refused" in lowered:
            return CheckResult(name, False, "连接被拒绝")
        return CheckResult(name, False, str(exc))


def resolve_host(host: str) -> str:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        addrs = sorted({info[4][0] for info in infos})
        return ", ".join(addrs[:3])
    except Exception as exc:  # noqa: BLE001
        return f"FAIL: {exc}"


def lookup_public_ip() -> str:
    for url in ("https://ipinfo.io/json", "https://ifconfig.me/all.json"):
        try:
            with urllib.request.urlopen(url, timeout=8) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if "ip" in payload:
                country = payload.get("country", "?")
                org = payload.get("org", payload.get("asn", "?"))
                return f"{payload['ip']} ({country}, {org})"
        except Exception:  # noqa: BLE001
            continue
    return "unknown"


def print_proxy_env() -> None:
    keys = [key for key in os.environ if "proxy" in key.lower() or key in {"HTTP_PROXY", "HTTPS_PROXY"}]
    if not keys:
        print("  (none)")
        return
    for key in sorted(keys):
        print(f"  {key}={os.environ[key]}")


def diagnose(results: list[CheckResult]) -> list[str]:
    by_name = {item.name: item for item in results}
    notes: list[str] = []

    google = by_name.get("Google")
    baidu = by_name.get("Baidu")
    chatgpt = by_name.get("ChatGPT")
    openai = by_name.get("OpenAI API")
    cursor = by_name.get("Cursor")

    if baidu and baidu.ok and google and not google.ok:
        notes.append("国内网站正常、Google 不通：常见于防火墙/运营商国际出口限制（中国大陆常见）。")

    if google and google.ok and chatgpt and not chatgpt.ok:
        notes.append("Google 能开但 ChatGPT 不行：通常是 OpenAI 地区限制或 IP 被风控，不一定是本地网络全断。")

    if chatgpt and not chatgpt.ok and openai and not openai.ok:
        notes.append("ChatGPT 和 OpenAI API 都不通：需要稳定海外网络，普通 DNS 修改通常无效。")

    if cursor and cursor.ok:
        notes.append("Cursor 官网可访问：Cursor 本身可用，可优先用 Composer / Claude 模型。")

    if google and not google.ok and baidu and not baidu.ok:
        notes.append("国内外网站都不通：先检查 Wi-Fi/网线、路由器、是否开了错误代理、DNS 是否异常。")

    if not notes:
        notes.append("网络看起来基本正常。若个别服务失败，多半是服务商地区策略，不是本机全断网。")

    return notes


def main() -> int:
    print("Network diagnostic")
    print("=" * 50)
    print(f"OS: {platform.system()} {platform.release()}")
    print(f"Public IP: {lookup_public_ip()}")
    print("\nProxy environment:")
    print_proxy_env()

    print("\nDNS resolution:")
    for host in DNS_HOSTS:
        print(f"  {host}: {resolve_host(host)}")

    print("\nHTTP connectivity:")
    results: list[CheckResult] = []
    for name, url in TARGETS:
        result = check_url(name, url)
        results.append(result)
        status = "OK" if result.ok else "FAIL"
        print(f"  [{status}] {name}: {result.detail}")

    if platform.system() == "Windows":
        print("\nWindows route snippet:")
        print(run_cmd(["route", "print"]))
    else:
        print("\nRoute snippet:")
        print(run_cmd(["ip", "route"]) if shutil_which("ip") else run_cmd(["netstat", "-rn"]))

    print("\nDiagnosis:")
    for note in diagnose(results):
        print(f"  - {note}")

    print("\nSuggested fixes:")
    print("  1. 先确认基础网络：浏览器能否打开 baidu.com")
    print("  2. 若只有 Google/GPT 不通：这是地区限制，需稳定海外网络（VPN/专线）")
    print("  3. 关闭错误代理：系统设置和 Cursor 里检查 HTTP_PROXY / 系统代理")
    print("  4. DNS 可试 223.5.5.5 或 119.29.29.29，但无法单独解开 GPT")
    print("  5. Cursor 可先用 Composer / Claude，不依赖 GPT")
    return 0


def shutil_which(command: str) -> bool:
    from shutil import which

    return which(command) is not None


if __name__ == "__main__":
    raise SystemExit(main())

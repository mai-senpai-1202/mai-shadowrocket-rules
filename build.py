#!/usr/bin/env python3
"""Build mai_rules.conf from the upstream lazy group config.

Rules: domestic direct, foreign proxy, unmatched proxy.
No DNS settings are written; DNS comes from the subscription.
The output contains only generic region words, no subscription,
provider, node or account information.
"""
import re
import sys
import urllib.request
from datetime import datetime, timezone, timedelta

UPSTREAM = "https://raw.githubusercontent.com/LOWERTOP/Shadowrocket/main/lazy_group.conf"
UPDATE_URL = "https://raw.githubusercontent.com/mai-senpai-1202/mai-shadowrocket-rules/release/mai_rules.conf"
OUT = "mai_rules.conf"

# Exclude subscription info entries and dedicated-line nodes from service groups.
NODE_FILTER = r"^((?!(剩余|到期|官网|订阅|流量|重置|节点已调整|请手动更新|专线|测试)).)*$"
# High multiplier markers (2x and above) stay out of auto-test groups.
HIGH = r"((?<![\d.])[2-9](\.\d+)?\s*[xX倍]|(?<![\d.])[1-9]\d+(\.\d+)?\s*[xX倍])"
AUTO_EXCLUDE = rf"({HIGH}|测试|专线|剩余|到期|官网|订阅|流量|重置)"

REGIONS = [
    ("香港节点", r"🇭🇰|(?<![A-Za-z])HK(?![A-Za-z])|Hong|hong|香港|深港|沪港|京港|港"),
    ("台湾节点", r"🇹🇼|(?<![A-Za-z])TW(?![A-Za-z])|TWN|Taiwan|Taipei|taiwan|台湾|台灣|台北|台中|新北|彰化"),
    ("日本节点", r"🇯🇵|(?<![A-Za-z])JP(?![A-Za-z])|Japan|japan|Tokyo|tokyo|日本|东京|大阪|京日|苏日|沪日|上日|川日|深日|广日"),
    ("新加坡节点", r"🇸🇬|(?<![A-Za-z])SG(?![A-Za-z])|Sing|sing|新加坡|狮城|沪新|京新|深新|杭新|广新"),
    ("韩国节点", r"🇰🇷|(?<![A-Za-z])KR(?![A-Za-z])|Korea|korea|KOR|韩国|首尔|韩|韓|春川"),
    ("美国节点", r"🇺🇸|(?<![A-Za-z])US(?![A-Za-z])|USA|America|america|United States|美国|凤凰城|洛杉矶|西雅图|芝加哥|纽约|沪美"),
]
ASIA_WORDS = r"🇯🇵|(?<![A-Za-z])JP(?![A-Za-z])|Japan|japan|Tokyo|tokyo|日本|东京|大阪|🇸🇬|(?<![A-Za-z])SG(?![A-Za-z])|Sing|sing|新加坡|狮城|🇰🇷|(?<![A-Za-z])KR(?![A-Za-z])|Korea|korea|KOR|韩国|首尔"

GROUP_ORDER = "PROXY,香港节点,台湾节点,日本节点,新加坡节点,韩国节点,美国节点,亚洲优化"
ASIA_INDEX = 7  # position of 亚洲优化 in GROUP_ORDER

# service -> default index into its policy list
SERVICES_PROXY = ["AI服务", "Netflix服务", "Disney+服务", "Max服务", "TikTok服务", "PayPal服务", "Amazon服务"]
SERVICES_ASIA = ["YouTube服务", "Spotify服务", "Telegram服务", "X服务", "Facebook服务", "谷歌"]
SERVICES_DIRECT = ["苹果", "微软", "B站", "游戏"]

# Bank and payment apps that must never go through a proxy. Broad,
# generic list covering common banks, not any one person's apps.
_BM = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Shadowrocket"
DIRECT_RULES = [
    f"RULE-SET,{_BM}/{name}/{name}.list,DIRECT"
    for name in ("ICBC", "CCB", "ABC", "BOC", "CMB", "BOCOM", "PSBC", "CEB", "UnionPay")
] + [
    f"DOMAIN-SUFFIX,{domain},DIRECT"
    for domain in (
        "alipay.com", "spdb.com.cn", "citicbank.com", "cmbc.com.cn",
        "pingan.com", "hxb.com.cn", "cgbchina.com.cn", "cib.com.cn",
        "bankofbeijing.com.cn", "bosc.cn", "mybank.cn", "webank.com",
    )
]

AD_RULES = [
    "RULE-SET,https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Shadowrocket/Advertising/Advertising.list,广告拦截",
    "DOMAIN-SET,https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Shadowrocket/Advertising/Advertising_Domain.list,广告拦截",
]

DNS_KEYS = ("dns-server", "direct-dns-server", "fallback-dns-server",
            "hijack-dns", "proxy-dns-server")


def auto_group(name, words, exclude=AUTO_EXCLUDE):
    regex = rf"(?=.*({words}))^((?!{exclude}).)*$"
    return (f"{name} = url-test,url=http://www.gstatic.com/generate_204,"
            f"interval=600,tolerance=100,timeout=5,select=0,"
            f"policy-regex-filter={regex}")


def proxy_group_section():
    lines = ["[Proxy Group]"]
    # Outer groups carry no regex, so their defaults apply and survive
    # updates. All individual nodes live in one inner group at the end
    # of each list; a regex on the outer group would make the app
    # ignore the default and pick the first node.
    for name in SERVICES_PROXY:
        lines.append(f"{name} = select,{GROUP_ORDER},全部节点,policy-select-name=PROXY")
    for name in SERVICES_ASIA:
        lines.append(f"{name} = select,{GROUP_ORDER},全部节点,policy-select-name=亚洲优化")
    for name in SERVICES_DIRECT:
        lines.append(f"{name} = select,DIRECT,{GROUP_ORDER},全部节点,policy-select-name=DIRECT")
    lines.append(f"全部节点 = select,policy-regex-filter={NODE_FILTER}")
    lines.append("广告拦截 = select,REJECT,DIRECT,policy-select-name=REJECT")
    lines.append(auto_group("亚洲优化", ASIA_WORDS))
    region_exclude = r"(测试|专线|剩余|到期|官网|订阅|流量|重置)"
    for name, words in REGIONS:
        lines.append(auto_group(name, words, region_exclude))
    return "\n".join(lines) + "\n\n"


def build(text):
    # Drop active DNS settings; comments stay.
    kept = []
    for line in text.splitlines():
        stripped = line.strip()
        if any(stripped.startswith(k + " ") or stripped.startswith(k + "=")
               for k in DNS_KEYS):
            continue
        kept.append(line)
    text = "\n".join(kept) + "\n"

    # Point config auto-update at this repository.
    if "update-url" not in text:
        text = text.replace("[General]\n", f"[General]\nupdate-url = {UPDATE_URL}\n", 1)

    # Replace the whole proxy group section.
    start = text.index("[Proxy Group]")
    end = text.index("[Rule]")
    text = text[:start] + proxy_group_section() + text[end:]

    # Remap upstream rule references to our group names. Fresh names also
    # avoid the app restoring a stale per-group selection by name.
    remap = {
        ",AI\n": ",AI服务\n", ",YOUTUBE\n": ",YouTube服务\n",
        ",NETFLIX\n": ",Netflix服务\n", ",DISNEY+\n": ",Disney+服务\n",
        ",MAX\n": ",Max服务\n", ",SPOTIFY\n": ",Spotify服务\n",
        ",TELEGRAM\n": ",Telegram服务\n", ",PAYPAL\n": ",PayPal服务\n",
        ",TWITTER\n": ",X服务\n", ",FACEBOOK\n": ",Facebook服务\n",
        ",AMAZON\n": ",Amazon服务\n", ",TIKTOK\n": ",TikTok服务\n",
        ",游戏平台\n": ",游戏\n", ",微软服务\n": ",微软\n",
        ",谷歌服务\n": ",谷歌\n", ",苹果服务\n": ",苹果\n",
        ",哔哩哔哩\n": ",B站\n",
    }
    for old, new in remap.items():
        text = text.replace(old, new)

    # Ad blocking first.
    first_rule = text.index("\nRULE-SET,") + 1
    text = text[:first_rule] + "\n".join(AD_RULES + DIRECT_RULES) + "\n" + text[first_rule:]

    stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    text = f"# mai_rules.conf built {stamp} Asia/Shanghai\n" + text
    return text


def check(text):
    problems = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if any(stripped.startswith(k + " ") or stripped.startswith(k + "=")
               for k in DNS_KEYS):
            problems.append(f"active DNS setting: {stripped}")
    body = "\n".join(l for l in text.splitlines()
                     if not l.strip().startswith("#"))
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", body):
        problems.append("email address found")
    if re.search(r"(token|password|secret|api_key)\s*=", body, re.I):
        problems.append("credential-like parameter found")
    for anchor in ("[Proxy Group]", "[Rule]", "FINAL,PROXY", "广告拦截",
                   "亚洲优化", "update-url"):
        if anchor not in text:
            problems.append(f"missing anchor: {anchor}")
    return problems


def main():
    with urllib.request.urlopen(UPSTREAM, timeout=30) as resp:
        upstream = resp.read().decode("utf-8")
    out = build(upstream)
    problems = check(out)
    if problems:
        print("BUILD FAILED:", *problems, sep="\n", file=sys.stderr)
        sys.exit(1)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(out)
    rules = out.count("RULE-SET,")
    print(f"OK {OUT}: {len(out.splitlines())} lines, {rules} rule sets")


if __name__ == "__main__":
    main()

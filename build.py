#!/usr/bin/env python3
"""Build mai_rules.conf from the upstream lazy group config.

Rules: domestic direct, foreign proxy, unmatched proxy.
No main DNS server is written; DNS comes from the subscription.
Two upstream stability settings are kept on purpose: Apple/iCloud
domains use the system DNS, and a failed direct lookup falls
back to the proxy.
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
NODE_FILTER = r"^((?!(剩余|到期|官网|订阅|流量|重置|节点已调整|请手动更新|测试)).)*$"
# High multiplier markers (2x and above) stay out of auto-test groups.
HIGH = r"((?<![\d.])[2-9](\.\d+)?\s*[xX×倍](?![A-Za-z])|(?<![\d.])[1-9]\d+(\.\d+)?\s*[xX×倍](?![A-Za-z])|[xX×]\s*([2-9](\.\d+)?|[1-9]\d+(\.\d+)?)(?![\d.A-Za-z]))"
AUTO_EXCLUDE = rf"({HIGH}|测试|专线|剩余|到期|官网|订阅|流量|重置|节点已调整|请手动更新)"

REGIONS = [
    ("香港节点", r"🇭🇰|(?<![A-Za-z])HK(?![A-Za-z])|Hong|hong|香港|深港|沪港|京港|港"),
    ("台湾节点", r"🇹🇼|(?<![A-Za-z])TW(?![A-Za-z])|TWN|Taiwan|Taipei|taiwan|台湾|台灣|台北|台中|新北|彰化"),
    ("日本节点", r"🇯🇵|(?<![A-Za-z])JP(?![A-Za-z])|Japan|japan|Tokyo|tokyo|日本|东京|大阪|京日|苏日|沪日|上日|川日|深日|广日"),
    ("新加坡节点", r"🇸🇬|(?<![A-Za-z])SG(?![A-Za-z])|Sing|sing|新加坡|狮城|沪新|京新|深新|杭新|广新"),
    ("韩国节点", r"🇰🇷|(?<![A-Za-z])KR(?![A-Za-z])|Korea|korea|KOR|韩国|首尔|韩|韓|春川"),
    ("美国节点", r"🇺🇸|(?<![A-Za-z])US(?![A-Za-z])|USA|America|america|United States|美国|凤凰城|洛杉矶|西雅图|芝加哥|纽约|沪美"),
    ("悉尼节点", r"🇦🇺|(?<![A-Za-z])AU(?![A-Za-z])|Sydney|sydney|悉尼|澳洲|澳大利亚"),
]
ASIA_WORDS = "|".join(words for name, words in REGIONS
                       if name in ("日本节点", "新加坡节点", "韩国节点"))

GROUP_ORDER = "PROXY,香港节点,台湾节点,日本节点,新加坡节点,韩国节点,美国节点,悉尼节点,亚洲优先"

# services grouped by their default policy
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
        lines.append(f"{name} = select,{GROUP_ORDER},全部节点,policy-select-name=亚洲优先")
    for name in SERVICES_DIRECT:
        lines.append(f"{name} = select,DIRECT,{GROUP_ORDER},全部节点,policy-select-name=DIRECT")
    lines.append(f"全部节点 = select,policy-regex-filter={NODE_FILTER}")
    lines.append("广告拦截 = select,DIRECT,REJECT,policy-select-name=DIRECT")
    # Fallback wrapper: Asia first, PROXY if the Asia group is
    # empty or unreachable. Nested groups in a fallback group
    # are not officially recommended, so this needs an on-device
    # check after publishing.
    lines.append(auto_group("亚洲优先", ASIA_WORDS))
    region_exclude = r"(测试|专线|剩余|到期|官网|订阅|流量|重置|节点已调整|请手动更新)"
    for name, words in REGIONS:
        # Dedicated-line nodes are allowed in the Sydney group only.
        exclude = region_exclude.replace("|专线", "") if name == "悉尼节点" else region_exclude
        lines.append(auto_group(name, words, exclude))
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

    # Drop the upstream Google-China redirect rewrite and its MITM
    # hostname: they only work with an installed decryption
    # certificate, and Google already routes through its own group.
    kept = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("^https?://(www.)?g.cn",
                                "^https?://(www.)?google.cn")):
            continue
        if stripped == "hostname = *.google.cn":
            continue
        kept.append(line)
    text = "\n".join(kept) + "\n"

    # Point config auto-update at this repository. Only an active
    # update-url line counts; a mention in a comment does not.
    lines = []
    found = False
    for line in text.splitlines():
        if re.match(r"\s*update-url\s*=", line):
            lines.append(f"update-url = {UPDATE_URL}")
            found = True
        else:
            lines.append(line)
    text = "\n".join(lines) + "\n"
    if not found:
        text = text.replace("[General]\n",
                            f"[General]\nupdate-url = {UPDATE_URL}\n", 1)

    # Replace the whole proxy group section.
    if "[Proxy Group]" not in text or "[Rule]" not in text:
        raise ValueError("upstream is missing [Proxy Group] or [Rule]")
    start = text.index("[Proxy Group]")
    end = text.index("[Rule]")
    if end < start:
        raise ValueError("upstream [Rule] comes before [Proxy Group]")
    text = text[:start] + proxy_group_section() + text[end:]

    # Remap upstream rule references to our group names. Fresh names also
    # avoid the app restoring a stale per-group selection by name.
    remap = {
        "AI": "AI服务", "YOUTUBE": "YouTube服务",
        "NETFLIX": "Netflix服务", "DISNEY+": "Disney+服务",
        "MAX": "Max服务", "SPOTIFY": "Spotify服务",
        "TELEGRAM": "Telegram服务", "PAYPAL": "PayPal服务",
        "TWITTER": "X服务", "FACEBOOK": "Facebook服务",
        "AMAZON": "Amazon服务", "TIKTOK": "TikTok服务",
        "游戏平台": "游戏", "微软服务": "微软",
        "谷歌服务": "谷歌", "苹果服务": "苹果",
        "哔哩哔哩": "B站",
    }
    lines = []
    for line in text.splitlines():
        m = re.match(r"^(.*),([^,]+?)((?:,no-resolve)?)\s*$", line)
        if m and m.group(2).strip() in remap and not line.strip().startswith("#"):
            line = f"{m.group(1)},{remap[m.group(2).strip()]}{m.group(3)}"
        lines.append(line)
    text = "\n".join(lines) + "\n"

    # Bank/payment direct first, then ad blocking, so an ad list can
    # never intercept a bank domain.
    lines = text.splitlines()
    in_rule = False
    insert_at = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "[Rule]":
            in_rule = True
            continue
        if in_rule and stripped and not stripped.startswith("#"):
            insert_at = i
            break
        if in_rule and stripped.startswith("["):
            break
    if insert_at is None:
        raise ValueError("no rules found in [Rule] section")
    lines[insert_at:insert_at] = DIRECT_RULES + AD_RULES
    text = "\n".join(lines) + "\n"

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
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "google.cn" in stripped or stripped.startswith(
                "^https?://(www.)?g.cn"):
            problems.append(f"google.cn rewrite/MITM kept: {stripped}")
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
        problems.append("email address found")
    for m in re.finditer(r"(?:token|password|secret|api_key)\s*=([^,，\s]*)",
                         text, re.I):
        value = m.group(1)
        # Upstream examples use short non-ASCII placeholders; anything
        # that looks like a real ASCII credential fails the build.
        if len(value) >= 4 and value.isascii():
            problems.append("credential-like parameter found")
            break
    if not any(line.strip() == f"update-url = {UPDATE_URL}"
               for line in text.splitlines()):
        problems.append("missing active update-url for this repository")
    for anchor in ("[Proxy Group]", "[Rule]"):
        if anchor not in text:
            problems.append(f"missing anchor: {anchor}")
    # Structural checks: a bad upstream rename must fail the build
    # instead of publishing rules that point at missing groups.
    builtins = {"DIRECT", "PROXY", "REJECT", "REJECT-DICT", "REJECT-ARRAY",
                "REJECT-200", "REJECT-IMG", "REJECT-TINYGIF",
                "REJECT-VIDEO", "REJECT-DROP", "REJECT-NO-DROP"}
    section = None
    groups = []
    group_refs = []
    rule_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped
            continue
        if not stripped or stripped.startswith("#"):
            continue
        if section == "[Proxy Group]" and "=" in stripped:
            name, _, rest = stripped.partition("=")
            groups.append(name.strip())
            parts = [x.strip() for x in rest.split(",")]
            if parts and parts[0] in ("select", "fallback"):
                group_refs += [x for x in parts[1:]
                               if "=" not in x]
        elif section == "[Rule]":
            rule_lines.append(stripped)
    for required in ("广告拦截", "亚洲优先", "全部节点"):
        if required not in groups:
            problems.append(f"missing group: {required}")
    seen = set()
    for name in groups:
        if name in seen:
            problems.append(f"duplicate group: {name}")
        seen.add(name)
    known = seen | builtins
    for ref in group_refs:
        if ref not in known:
            problems.append(f"group references missing policy: {ref}")
    for line in rule_lines:
        fields = [x.strip() for x in line.split(",")]
        policy = fields[-2] if fields[-1] in ("no-resolve",
                                              "extended-matching") \
            else fields[-1]
        if policy not in known:
            problems.append(f"rule references missing policy: {line}")
    if rule_lines:
        if rule_lines[:len(DIRECT_RULES)] != DIRECT_RULES:
            problems.append("bank direct rules must be the first rules")
        start = len(DIRECT_RULES)
        if rule_lines[start:start + len(AD_RULES)] != AD_RULES:
            problems.append("ad rules must follow bank direct rules")
        if not rule_lines[-1].startswith("FINAL,"):
            problems.append("FINAL must be the last rule")
    return list(dict.fromkeys(problems))

# ---- FlClash / Clash (mihomo) companion config ----
# Same groups, defaults and logic as the Shadowrocket config.
# Mihomo filter regexes use RE2: no lookbehind, so region words use
# word boundaries and the high-multiplier pattern guards decimals
# (0.3x economic nodes must stay in the Asia group).
CLASH_OUT = "mai_clash.yaml"
_BC = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash"
CLASH_BANKS = ("ICBC", "CCB", "ABC", "BOC", "CMB", "BOCOM", "PSBC",
               "CEB", "UnionPay")
CLASH_SERVICES = [
    # (group, providers, default) default is listed first: a Clash
    # select group defaults to its first entry.
    ("AI服务", ("OpenAI", "Claude", "Gemini", "Copilot"), "PROXY"),
    ("Netflix服务", ("Netflix",), "PROXY"),
    ("Disney+服务", ("Disney",), "PROXY"),
    ("Max服务", ("HBO",), "PROXY"),
    ("TikTok服务", ("TikTok",), "PROXY"),
    ("PayPal服务", ("PayPal",), "PROXY"),
    ("Amazon服务", ("Amazon",), "PROXY"),
    ("YouTube服务", ("YouTube",), "亚洲优先"),
    ("Spotify服务", ("Spotify",), "亚洲优先"),
    ("Telegram服务", ("Telegram",), "亚洲优先"),
    ("X服务", ("Twitter",), "亚洲优先"),
    ("Facebook服务", ("Facebook",), "亚洲优先"),
    ("谷歌", ("Google",), "亚洲优先"),
    ("苹果", ("Apple",), "DIRECT"),
    ("微软", ("Microsoft",), "DIRECT"),
    ("B站", ("BiliBili",), "DIRECT"),
    ("游戏", ("Game", "Steam", "Epic", "Nintendo", "Sony",
              "PlayStation", "Xbox"), "DIRECT"),
]
CLASH_REGIONS = [
    ("香港节点", r"🇭🇰|\bHK\b|[Hh]ong ?[Kk]ong|香港|深港|沪港|京港"),
    ("台湾节点", r"🇹🇼|\bTW\b|[Tt]aiwan|[Tt]aipei|台湾|台灣|台北|台中|新北|彰化"),
    ("日本节点", r"🇯🇵|\bJP\b|[Jj]apan|[Tt]okyo|日本|东京|大阪|京日|苏日|沪日|上日|川日|深日|广日"),
    ("新加坡节点", r"🇸🇬|\bSG\b|[Ss]ingapore|新加坡|狮城|沪新|京新|深新|杭新|广新"),
    ("韩国节点", r"🇰🇷|\bKR\b|[Kk]orea|韩国|首尔|韓|春川"),
    ("美国节点", r"🇺🇸|\bUS\b|USA|[Aa]merica|[Uu]nited [Ss]tates|美国|凤凰城|洛杉矶|西雅图|芝加哥|纽约|沪美"),
    ("悉尼节点", r"🇦🇺|\bAU\b|[Ss]ydney|悉尼|澳洲|澳大利亚"),
]
CLASH_ASIA = "|".join(w for n, w in CLASH_REGIONS
                      if n in ("日本节点", "新加坡节点", "韩国节点"))
CLASH_INFO = r"剩余|到期|官网|订阅|流量|重置|节点已调整|请手动更新"
CLASH_HIGH = (r"(^|[^0-9.])([2-9]|[1-9][0-9]+)(\.[0-9]+)?\s*[xX×倍]"
              r"|[xX×]\s*([2-9]|[1-9][0-9]+)([^0-9.]|$)")
CLASH_ORDER = ["PROXY", "香港节点", "台湾节点", "日本节点",
               "新加坡节点", "韩国节点", "美国节点", "悉尼节点",
               "亚洲优先", "全部节点"]


def _yaml_list(items, indent):
    return "\n".join(f"{indent}- {x}" for x in items)


def build_clash():
    providers = list(CLASH_BANKS) + ["Advertising", "China", "Lan"]
    for _, names, _ in CLASH_SERVICES:
        providers += [n for n in names if n not in providers]
    lines = []
    stamp = datetime.now(timezone(timedelta(hours=8))).strftime(
        "%Y-%m-%d %H:%M:%S")
    lines.append(f"# mai_clash.yaml built {stamp} Asia/Shanghai")
    lines.append("# FlClash / Clash (mihomo) 版：与小火箭版同分组同默认值。")
    lines.append("# 使用方法：把下面 proxy-providers 里 subscription 的 url")
    lines.append("# 换成你自己的订阅链接（只改你手机上那份，不要提交到任何仓库），")
    lines.append("# 再导入 FlClash。规则清单每天由客户端自动更新。")
    lines.append("# 成品以 release 分支链接为准；仓库根目录")
    lines.append("# mai_clash.template.yaml 只是模板，不要直接导入。")
    lines.append("mixed-port: 7890")
    lines.append("allow-lan: false")
    lines.append("mode: rule")
    lines.append("log-level: info")
    lines.append("ipv6: true")
    lines.append("unified-delay: true")
    lines.append("tcp-concurrent: true")
    lines.append("")
    lines.append("proxy-providers:")
    lines.append("  subscription:")
    lines.append("    type: http")
    lines.append('    url: "在此粘贴你的订阅链接"')
    lines.append("    interval: 86400")
    lines.append("    path: ./providers/subscription.yaml")
    lines.append("    health-check:")
    lines.append("      enable: true")
    lines.append("      url: http://www.gstatic.com/generate_204")
    lines.append("      interval: 600")
    lines.append("")
    lines.append("proxy-groups:")
    # PROXY: every real node, info entries excluded.
    lines.append("  - name: PROXY")
    lines.append("    type: select")
    lines.append("    use: [subscription]")
    lines.append(f"    exclude-filter: '{CLASH_INFO}'")
    for name, _, default in CLASH_SERVICES:
        order = [default] + [x for x in CLASH_ORDER if x != default]
        if default == "DIRECT":
            order = ["DIRECT"] + CLASH_ORDER
        lines.append(f"  - name: {name}")
        lines.append("    type: select")
        lines.append("    proxies:")
        lines.append(_yaml_list(order, "      "))
    lines.append("  - name: 全部节点")
    lines.append("    type: select")
    lines.append("    use: [subscription]")
    lines.append(f"    exclude-filter: '{CLASH_INFO}|测试'")
    lines.append("  - name: 广告拦截")
    lines.append("    type: select")
    lines.append("    proxies: [DIRECT, REJECT]")
    lines.append("  - name: 亚洲优先")
    lines.append("    type: url-test")
    lines.append("    use: [subscription]")
    lines.append(f"    filter: '{CLASH_ASIA}'")
    lines.append(f"    exclude-filter: '{CLASH_HIGH}|测试|专线|{CLASH_INFO}'")
    lines.append("    url: http://www.gstatic.com/generate_204")
    lines.append("    interval: 600")
    lines.append("    tolerance: 100")
    for name, words in CLASH_REGIONS:
        exclude = f"测试|{CLASH_INFO}" if name == "悉尼节点" \
            else f"测试|专线|{CLASH_INFO}"
        lines.append(f"  - name: {name}")
        lines.append("    type: url-test")
        lines.append("    use: [subscription]")
        lines.append(f"    filter: '{words}'")
        lines.append(f"    exclude-filter: '{exclude}'")
        lines.append("    url: http://www.gstatic.com/generate_204")
        lines.append("    interval: 600")
        lines.append("    tolerance: 100")
    lines.append("")
    lines.append("rule-providers:")
    for name in providers:
        lines.append(f"  {name}:")
        lines.append("    type: http")
        lines.append("    behavior: classical")
        lines.append("    format: yaml")
        lines.append(f"    url: {_BC}/{name}/{name}.yaml")
        lines.append("    interval: 86400")
        lines.append(f"    path: ./ruleset/{name}.yaml")
    lines.append("")
    lines.append("rules:")
    # Bank/payment direct first, then ads, same as Shadowrocket.
    for name in CLASH_BANKS:
        lines.append(f"  - RULE-SET,{name},DIRECT")
    for domain in ("alipay.com", "spdb.com.cn", "citicbank.com",
                   "cmbc.com.cn", "pingan.com", "hxb.com.cn",
                   "cgbchina.com.cn", "cib.com.cn",
                   "bankofbeijing.com.cn", "bosc.cn", "mybank.cn",
                   "webank.com"):
        lines.append(f"  - DOMAIN-SUFFIX,{domain},DIRECT")
    lines.append("  - RULE-SET,Advertising,广告拦截")
    for group, names, _ in CLASH_SERVICES:
        for name in names:
            lines.append(f"  - RULE-SET,{name},{group}")
    lines.append("  - RULE-SET,Lan,DIRECT")
    lines.append("  - RULE-SET,China,DIRECT")
    lines.append("  - GEOIP,CN,DIRECT")
    lines.append("  - MATCH,PROXY")
    return "\n".join(lines) + "\n"


def check_clash(text):
    problems = []
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
        problems.append("clash: email address found")
    for anchor in ("proxy-groups:", "rule-providers:", "rules:",
                   "亚洲优先", "全部节点", "广告拦截",
                   "MATCH,PROXY", "在此粘贴你的订阅链接"):
        if anchor not in text:
            problems.append(f"clash: missing anchor: {anchor}")
    rule_lines = [l.strip()[2:] for l in text.splitlines()
                  if l.strip().startswith("- RULE-SET")
                  or l.strip().startswith("- MATCH")
                  or l.strip().startswith("- DOMAIN")
                  or l.strip().startswith("- GEOIP")]
    if rule_lines and not rule_lines[-1].startswith("MATCH,"):
        problems.append("clash: MATCH must be the last rule")
    bank = [f"RULE-SET,{n},DIRECT" for n in CLASH_BANKS]
    if rule_lines[:len(bank)] != bank:
        problems.append("clash: bank direct rules must be first")
    return problems



def main():
    with urllib.request.urlopen(UPSTREAM, timeout=30) as resp:
        upstream = resp.read().decode("utf-8")
    out = build(upstream)
    clash = build_clash()
    problems = check(out) + check_clash(clash)
    if problems:
        print("BUILD FAILED:", *problems, sep="\n", file=sys.stderr)
        sys.exit(1)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(out)
    with open(CLASH_OUT, "w", encoding="utf-8") as fh:
        fh.write(clash)
    rules = out.count("RULE-SET,")
    print(f"OK {OUT}: {len(out.splitlines())} lines, {rules} rule sets")
    print(f"OK {CLASH_OUT}: {len(clash.splitlines())} lines")


if __name__ == "__main__":
    main()

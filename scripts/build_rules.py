#!/usr/bin/env python3
"""Build Surge rulesets for China and Apple CN/iCloud from upstream sources.

Outputs:
  - Surge/China/China.list        (RULE-SET: 50 safe Chinese/corporate/IDN TLDs)
  - Surge/China/China_Domain.list (DOMAIN-SET: merged & pruned CN domain set)
  - Surge/Apple/Apple.list        (RULE-SET: regular Apple CN CDN + iCloud, excluding APNs/Auth/Update)
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHINA_DIR = ROOT / "Surge" / "China"
APPLE_DIR = ROOT / "Surge" / "Apple"
MIHOMO_CHINA_DIR = ROOT / "Mihomo" / "China"
MIHOMO_APPLE_DIR = ROOT / "Mihomo" / "Apple"

URLS = {
    "meta_cn": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/cn.list",
    "loyal_direct": "https://raw.githubusercontent.com/Loyalsoldier/surge-rules/release/ruleset/direct.txt",
    "bm7_chinamax_domain": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Surge/ChinaMax/ChinaMax_Domain.list",
    "meta_apple_cn": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/apple-cn.list",
}

# 50 safe Chinese / corporate / IDN TLDs (strictly excludes `ms`).
CN_PRIMARY_TLDS = ["cn"]

CN_CORPORATE_TLDS = [
    "alibaba",
    "alipay",
    "anquan",
    "baidu",
    "citic",
    "icbc",
    "shouji",
    "sina",
    "sohu",
    "taobao",
    "tmall",
    "unicom",
    "wang",
    "weibo",
    "xihuan",
    "yun",
]

CN_IDN_TLDS = [
    ("xn--1qqw23a", "佛山"),
    ("xn--3bst00m", "集团"),
    ("xn--3ds443g", "在线"),
    ("xn--55qw42g", "公益"),
    ("xn--55qx5d", "公司"),
    ("xn--5tzm5g", "网站"),
    ("xn--6frz82g", "移动"),
    ("xn--6qq986b3xl", "我爱你"),
    ("xn--8y0a063a", "联通"),
    ("xn--9et52u", "时尚"),
    ("xn--9krt00a", "微博"),
    ("xn--czr694b", "商标"),
    ("xn--czrs0t", "商店"),
    ("xn--czru2d", "商城"),
    ("xn--fiq228c5hs", "中文网"),
    ("xn--fiq64b", "中信"),
    ("xn--fiqs8s", "中国"),
    ("xn--fiqz9s", "中國"),
    ("xn--fjq720a", "娱乐"),
    ("xn--g2xx48c", "购物"),
    ("xn--hxt814e", "网店"),
    ("xn--imr513n", "餐厅"),
    ("xn--io0a7i", "网络"),
    ("xn--kput3i", "手机"),
    ("xn--nyqy26a", "健康"),
    ("xn--otu796d", "招聘"),
    ("xn--rhqv96g", "世界"),
    ("xn--ses554g", "网址"),
    ("xn--unup4y", "游戏"),
    ("xn--vhquv", "企业"),
    ("xn--vuq861b", "信息"),
    ("xn--xhq521b", "广东"),
    ("xn--zfr164b", "政务"),
]

SAFE_TLDS = set(CN_PRIMARY_TLDS) | set(CN_CORPORATE_TLDS) | {t for t, _ in CN_IDN_TLDS}

# Apple exclusions (APNs, Auth, App Store Update/TF, overseas-restricted services).
APPLE_EXCLUDE_SUFFIXES = {
    "push.apple.com",
    "push-apple.com.akadns.net",
    "gsa.apple.com",
    "idmsa.apple.com",
    "appleid.apple.com",
    "identity.ess.apple.com",
    "buy.itunes.apple.com",
    "testflight.apple.com",
    "beta.itunes.apple.com",
    "apple.news",
    "tv.apple.com",
    "mask.icloud.com",
    "mask-h2.icloud.com",
    "mask-api.icloud.com",
    "gspe1-ssl.ls.apple.com",
}

APPLE_CDN_SUFFIXES = [
    "aaplimg.com",
    "cdn-apple.com",
    "mzstatic.com",
    "apps.apple.com",
    "itunes.apple.com",
]

APPLE_ICLOUD_SUFFIXES = [
    "icloud.com",
    "icloud-content.com",
    "apple-cloudkit.com",
    "apple-livephotoskit.com",
    "icloud.com.akadns.net",
    "icloud.com.edgekey.net",
    "icloud.com.cn",
    "icloud-content.com.cn",
    "apple-icloud.cn",
    "appleicloud.cn",
    "icloud-apple.cn",
    "icloud.net.cn",
    "icloudapple.cn",
    "applemx-icloud.com",
    "me.com",
]

APPLE_EXTRA_EXACT = [
    "gsas.apple.com",
    "gdmf.apple.com",
    "bag.itunes.apple.com",
]


def build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def fetch_text(opener: urllib.request.OpenerDirector, url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "KW-RuleSet-Builder/1.0"})
    with opener.open(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def normalize_domain(raw: str) -> str:
    return raw.strip().lower().rstrip(".")


def matches_suffix_set(domain: str, suffix_set: set[str]) -> bool:
    if domain in suffix_set:
        return True
    parts = domain.split(".")
    for i in range(1, len(parts)):
        if ".".join(parts[i:]) in suffix_set:
            return True
    return False


def has_parent_in(domain: str, suffix_set: set[str]) -> bool:
    parts = domain.split(".")
    for i in range(1, len(parts)):
        if ".".join(parts[i:]) in suffix_set:
            return True
    return False


def load_list_file(path: pathlib.Path) -> list[str]:
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        entries.append(s)
    return entries


def parse_domain_set_lines(text: str, suffixes: set[str], exacts: set[str]) -> None:
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("+."):
            d = normalize_domain(s[2:])
            if d:
                suffixes.add(d)
        elif s.startswith("."):
            d = normalize_domain(s[1:])
            if d:
                suffixes.add(d)
        else:
            d = normalize_domain(s)
            if d:
                exacts.add(d)


def parse_classical_lines(text: str, suffixes: set[str], exacts: set[str]) -> None:
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split(",")
        if len(parts) < 2:
            continue
        rtype = parts[0].strip().upper()
        val = normalize_domain(parts[1])
        if not val:
            continue
        if rtype == "DOMAIN-SUFFIX":
            suffixes.add(val)
        elif rtype == "DOMAIN":
            exacts.add(val)


def is_apple_excluded(domain: str) -> bool:
    if matches_suffix_set(domain, APPLE_EXCLUDE_SUFFIXES):
        return True
    if "apple-relay." in domain:
        return True
    if domain.endswith("-buy.itunes.apple.com"):
        return True
    return False


def write_china_list(today: str) -> pathlib.Path:
    out_path = CHINA_DIR / "China.list"
    lines = [
        f"# China — generated {today}",
        "# Surge RULE-SET containing 50 safe Chinese, corporate, and IDN TLDs.",
        "# Designed to pair with Surge/China/China_Domain.list (DOMAIN-SET).",
        "# Deliberately excludes: `ms` (Microsoft/foreign domains),",
        "#   DOMAIN-KEYWORD,stripe, USER-AGENT, Android PROCESS-NAME, and IP-CIDR bloat.",
        "#",
        "# Primary ccTLD",
    ]
    for tld in CN_PRIMARY_TLDS:
        lines.append(f"DOMAIN-SUFFIX,{tld}")
    lines.append("")
    lines.append("# Chinese corporate / generic TLDs")
    for tld in CN_CORPORATE_TLDS:
        lines.append(f"DOMAIN-SUFFIX,{tld}")
    lines.append("")
    lines.append("# Chinese IDN TLDs (Punycode)")
    for tld, label in CN_IDN_TLDS:
        lines.append(f"DOMAIN-SUFFIX,{tld} # (.{label})")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def build_china_data(opener: urllib.request.OpenerDirector) -> tuple[list[str], list[str]]:
    suffixes: set[str] = set()
    exacts: set[str] = set()

    print("Fetching MetaCubeX geosite/cn.list ...")
    parse_domain_set_lines(fetch_text(opener, URLS["meta_cn"]), suffixes, exacts)

    print("Fetching Loyalsoldier direct.txt ...")
    parse_classical_lines(fetch_text(opener, URLS["loyal_direct"]), suffixes, exacts)

    print("Fetching blackmatrix7 ChinaMax_Domain.list ...")
    parse_domain_set_lines(fetch_text(opener, URLS["bm7_chinamax_domain"]), suffixes, exacts)

    # Custom direct additions
    custom_direct = load_list_file(CHINA_DIR / "custom_direct.txt")
    parse_domain_set_lines("\n".join(custom_direct), suffixes, exacts)

    # Custom exclusions
    excludes = {normalize_domain(x).lstrip(".") for x in load_list_file(CHINA_DIR / "custom_exclude.txt")}

    all_suffixes_for_prune = suffixes | SAFE_TLDS

    pruned_suffixes: set[str] = set()
    for d in suffixes:
        if "." not in d:
            continue
        if matches_suffix_set(d, excludes):
            continue
        if d in SAFE_TLDS or has_parent_in(d, all_suffixes_for_prune):
            continue
        pruned_suffixes.add(d)

    pruned_exacts: set[str] = set()
    for d in exacts:
        if "." not in d:
            continue
        if matches_suffix_set(d, excludes):
            continue
        if d in SAFE_TLDS or d in pruned_suffixes or has_parent_in(d, all_suffixes_for_prune):
            continue
        pruned_exacts.add(d)

    return sorted(pruned_exacts), sorted(pruned_suffixes)


def write_china_domain_list(today: str, final_exacts: list[str], final_suffixes: list[str]) -> tuple[pathlib.Path, int, int]:
    out_path = CHINA_DIR / "China_Domain.list"
    header = [
        f"# China_Domain — generated {today}",
        "# Surge DOMAIN-SET merged & pruned from:",
        "#   - MetaCubeX/meta-rules-dat geosite/cn.list",
        "#   - Loyalsoldier/surge-rules direct.txt",
        "#   - blackmatrix7/ios_rule_script ChinaMax_Domain.list",
        "#   - Surge/China/custom_direct.txt",
        "# Filtered by Surge/China/custom_exclude.txt and pruned against",
        "# the 50 TLDs in Surge/China/China.list (including all *.cn).",
        f"# Entries: {len(final_exacts)} exact + {len(final_suffixes)} suffix = {len(final_exacts) + len(final_suffixes)} total",
    ]
    body = final_exacts + [f".{d}" for d in final_suffixes]
    out_path.write_text("\n".join(header + body) + "\n", encoding="utf-8")
    return out_path, len(final_exacts), len(final_suffixes)


def write_mihomo_china_list(today: str, final_exacts: list[str], final_suffixes: list[str]) -> tuple[pathlib.Path, int]:
    out_path = MIHOMO_CHINA_DIR / "China.list"
    tld_list = CN_PRIMARY_TLDS + CN_CORPORATE_TLDS + [t for t, _ in CN_IDN_TLDS]
    total = len(tld_list) + len(final_exacts) + len(final_suffixes)
    header = [
        f"# China — generated {today}",
        "# Mihomo domain ruleset (behavior: domain, format: text).",
        "# No inline comments allowed (Mihomo TextRule skips only lines starting with # or //).",
        "# Merged & pruned from:",
        "#   - MetaCubeX/meta-rules-dat geosite/cn.list",
        "#   - Loyalsoldier/surge-rules direct.txt",
        "#   - blackmatrix7/ios_rule_script ChinaMax_Domain.list",
        "#   - Surge/China/custom_direct.txt",
        "# Filtered by Surge/China/custom_exclude.txt; excludes `ms` and foreign/conflicting domains.",
        f"# Entries: {len(tld_list)} TLDs + {len(final_exacts)} exact + {len(final_suffixes)} suffix = {total} total",
    ]
    body = [f"+.{t}" for t in tld_list] + final_exacts + [f"+.{d}" for d in final_suffixes]
    out_path.write_text("\n".join(header + body) + "\n", encoding="utf-8")
    return out_path, total


def build_apple_data(opener: urllib.request.OpenerDirector) -> tuple[list[str], list[str], list[str]]:
    print("Fetching MetaCubeX geosite/apple-cn.list ...")
    raw = fetch_text(opener, URLS["meta_apple_cn"])

    cn_exact_candidates: set[str] = set()
    cn_suffix_candidates: set[str] = set()
    parse_domain_set_lines(raw, cn_suffix_candidates, cn_exact_candidates)

    for d in APPLE_EXTRA_EXACT:
        cn_exact_candidates.add(normalize_domain(d))

    all_suffixes = sorted(set(APPLE_CDN_SUFFIXES) | set(APPLE_ICLOUD_SUFFIXES))

    # Filter out APNs, Auth, App Store Update/TF, and overseas-restricted services.
    filtered_suffixes = [d for d in all_suffixes if not is_apple_excluded(d)]
    filtered_suffix_set = set(filtered_suffixes)

    exact_domains: set[str] = set()
    for d in cn_exact_candidates | cn_suffix_candidates:
        if d == "apple.com" or is_apple_excluded(d):
            continue
        if matches_suffix_set(d, filtered_suffix_set):
            continue
        exact_domains.add(d)

    sorted_exact = sorted(exact_domains)
    cdn_sufs = [d for d in APPLE_CDN_SUFFIXES if d in filtered_suffix_set]
    icloud_sufs = [d for d in APPLE_ICLOUD_SUFFIXES if d in filtered_suffix_set]
    return cdn_sufs, icloud_sufs, sorted_exact


def write_apple_list(
    today: str, cdn_sufs: list[str], icloud_sufs: list[str], sorted_exact: list[str]
) -> tuple[pathlib.Path, int, int]:
    out_path = APPLE_DIR / "Apple.list"
    lines = [
        f"# Apple — generated {today}",
        "# Regular Apple CN/CDN domains and China/regular iCloud domains.",
        "# Source: MetaCubeX/meta-rules-dat geosite/apple-cn.list + curated suffixes.",
        "# Strictly excludes:",
        "#   - APNs (push.apple.com, push-apple.com.akadns.net)",
        "#   - Apple Auth (gsa.apple.com, idmsa.apple.com, appleid.apple.com, identity.ess.apple.com)",
        "#   - App Store Update/TestFlight (buy.itunes.apple.com, *-buy.itunes.apple.com, testflight.apple.com, beta.itunes.apple.com)",
        "#   - Overseas-restricted services (apple.news, tv.apple.com, apple-relay.*, mask*.icloud.com, gspe1-ssl.ls.apple.com)",
        "#   - Blanket DOMAIN-SUFFIX,apple.com",
        f"# Entries: {len(sorted_exact)} exact + {len(cdn_sufs) + len(icloud_sufs)} suffix",
        "",
        "# Regular Apple CDN suffixes",
    ]
    for d in cdn_sufs:
        lines.append(f"DOMAIN-SUFFIX,{d}")
    lines.append("")
    lines.append("# China & regular iCloud suffixes")
    for d in icloud_sufs:
        lines.append(f"DOMAIN-SUFFIX,{d}")
    lines.append("")
    lines.append("# Filtered Apple CN/CDN exact hosts")
    for d in sorted_exact:
        lines.append(f"DOMAIN,{d}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path, len(sorted_exact), len(cdn_sufs) + len(icloud_sufs)


def write_mihomo_apple_list(
    today: str, cdn_sufs: list[str], icloud_sufs: list[str], sorted_exact: list[str]
) -> tuple[pathlib.Path, int]:
    out_path = MIHOMO_APPLE_DIR / "Apple.list"
    total = len(cdn_sufs) + len(icloud_sufs) + len(sorted_exact)
    lines = [
        f"# Apple — generated {today}",
        "# Mihomo domain ruleset (behavior: domain, format: text).",
        "# No inline comments allowed (Mihomo TextRule skips only lines starting with # or //).",
        "# Regular Apple CN/CDN domains and China/regular iCloud domains.",
        "# Source: MetaCubeX/meta-rules-dat geosite/apple-cn.list + curated suffixes.",
        "# Strictly excludes:",
        "#   - APNs (push.apple.com, push-apple.com.akadns.net)",
        "#   - Apple Auth (gsa.apple.com, idmsa.apple.com, appleid.apple.com, identity.ess.apple.com)",
        "#   - App Store Update/TestFlight (buy.itunes.apple.com, *-buy.itunes.apple.com, testflight.apple.com, beta.itunes.apple.com)",
        "#   - Overseas-restricted services (apple.news, tv.apple.com, apple-relay.*, mask*.icloud.com, gspe1-ssl.ls.apple.com)",
        "#   - Blanket +.apple.com",
        f"# Entries: {len(sorted_exact)} exact + {len(cdn_sufs) + len(icloud_sufs)} suffix = {total} total",
    ]
    lines.extend(f"+.{d}" for d in cdn_sufs)
    lines.extend(f"+.{d}" for d in icloud_sufs)
    lines.extend(sorted_exact)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path, total


def verify_outputs(
    china_list: pathlib.Path,
    china_domain_list: pathlib.Path,
    apple_list: pathlib.Path,
    mihomo_china_list: pathlib.Path,
    mihomo_apple_list: pathlib.Path,
) -> None:
    # 1. Verify Surge China.list
    china_rules = [
        ln.split("#", 1)[0].strip()
        for ln in china_list.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert "DOMAIN-SUFFIX,cn" in china_rules, "China.list missing DOMAIN-SUFFIX,cn"
    assert "DOMAIN-SUFFIX,ms" not in china_rules, "China.list must NOT contain DOMAIN-SUFFIX,ms"
    assert len(china_rules) == 50, f"Expected 50 TLDs in China.list, got {len(china_rules)}"

    # 2. Verify Surge China_Domain.list
    cd_exacts: set[str] = set()
    cd_suffixes: set[str] = set()
    for ln in china_domain_list.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("."):
            cd_suffixes.add(s[1:])
        else:
            cd_exacts.add(s)

    total_cd = len(cd_exacts) + len(cd_suffixes)
    assert total_cd >= 100000, f"China_Domain.list too small: {total_cd}"
    assert "baidustatic.com" in cd_suffixes, "China_Domain.list missing .baidustatic.com"
    assert "95533.com" in cd_suffixes, "China_Domain.list missing .95533.com"

    forbidden_cd = [
        "steamcommunity-a.akamaihd.net",
        "stripe.com",
        "huggingface.co",
        "futunn.com",
        "analytics.strava.com",
    ]
    for dom in forbidden_cd:
        assert dom not in cd_exacts and dom not in cd_suffixes, f"Forbidden domain present in China_Domain.list: {dom}"
    cn_leaks = [d for d in cd_suffixes if d == "cn" or d.endswith(".cn")]
    assert not cn_leaks, f"China_Domain.list contains unpruned .cn suffixes: {cn_leaks[:10]}"
    cn_exact_leaks = [d for d in cd_exacts if d == "cn" or d.endswith(".cn")]
    assert not cn_exact_leaks, f"China_Domain.list contains unpruned .cn exacts: {cn_exact_leaks[:10]}"

    # 3. Verify Surge Apple.list
    apple_rules = [
        ln.strip()
        for ln in apple_list.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    apple_domains = {r.split(",", 1)[1] for r in apple_rules if "," in r}
    assert "DOMAIN-SUFFIX,apple.com" not in apple_rules, "Apple.list must NOT contain bare DOMAIN-SUFFIX,apple.com"
    forbidden_apple = [
        "push.apple.com",
        "push-apple.com.akadns.net",
        "gsa.apple.com",
        "idmsa.apple.com",
        "appleid.apple.com",
        "identity.ess.apple.com",
        "buy.itunes.apple.com",
        "testflight.apple.com",
        "beta.itunes.apple.com",
    ]
    for dom in forbidden_apple:
        assert dom not in apple_domains, f"Forbidden Apple domain present in Apple.list: {dom}"
    for dom in apple_domains:
        assert not is_apple_excluded(dom), f"Excluded Apple host leaked into Apple.list: {dom}"

    # 4. Verify Mihomo China.list (behavior: domain, format: text)
    mc_entries: list[str] = []
    for ln in mihomo_china_list.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        assert "#" not in s, f"Inline # comment forbidden in Mihomo China.list: {s}"
        assert "/" not in s, f"Slash forbidden in Mihomo China.list: {s}"
        mc_entries.append(s)
    mc_set = set(mc_entries)
    assert len(mc_entries) >= 100000, f"Mihomo China.list too small: {len(mc_entries)}"
    assert len(mc_entries) == 50 + total_cd, (
        f"Mihomo China.list parity mismatch: {len(mc_entries)} != {50 + total_cd}"
    )
    assert "+.cn" in mc_set, "Mihomo China.list missing +.cn"
    assert "+.ms" not in mc_set and "ms" not in mc_set, "Mihomo China.list must NOT contain ms"
    assert "+.baidustatic.com" in mc_set, "Mihomo China.list missing +.baidustatic.com"
    assert "+.95533.com" in mc_set, "Mihomo China.list missing +.95533.com"
    for dom in forbidden_cd:
        assert dom not in mc_set and f"+.{dom}" not in mc_set, (
            f"Forbidden domain present in Mihomo China.list: {dom}"
        )

    # 5. Verify Mihomo Apple.list (behavior: domain, format: text)
    ma_entries: list[str] = []
    for ln in mihomo_apple_list.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        assert "#" not in s, f"Inline # comment forbidden in Mihomo Apple.list: {s}"
        assert "/" not in s, f"Slash forbidden in Mihomo Apple.list: {s}"
        ma_entries.append(s)
    ma_set = set(ma_entries)
    assert len(ma_entries) == len(apple_rules), (
        f"Mihomo Apple.list parity mismatch: {len(ma_entries)} != {len(apple_rules)}"
    )
    assert "+.icloud.com" in ma_set, "Mihomo Apple.list missing +.icloud.com"
    assert "www.apple.com" in ma_set, "Mihomo Apple.list missing www.apple.com"
    assert "+.apple.com" not in ma_set and "apple.com" not in ma_set, (
        "Mihomo Apple.list must NOT contain blanket apple.com"
    )
    for dom in forbidden_apple:
        assert dom not in ma_set and f"+.{dom}" not in ma_set, (
            f"Forbidden Apple domain present in Mihomo Apple.list: {dom}"
        )
    for entry in ma_entries:
        bare = entry[2:] if entry.startswith("+.") else entry
        assert not is_apple_excluded(bare), f"Excluded Apple host leaked into Mihomo Apple.list: {entry}"

    print(
        f"VERIFIED OK | Surge China.list={len(china_rules)} TLDs | "
        f"Surge China_Domain.list={total_cd} ({len(cd_exacts)} exact + {len(cd_suffixes)} suffix) | "
        f"Surge Apple.list={len(apple_rules)} rules | "
        f"Mihomo China.list={len(mc_entries)} rules | "
        f"Mihomo Apple.list={len(ma_entries)} rules"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Surge and Mihomo China and Apple rulesets.")
    parser.add_argument(
        "--proxy",
        default=os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY"),
        help="Optional HTTP/HTTPS proxy URL, e.g. http://127.0.0.1:6152",
    )
    args = parser.parse_args()

    today = dt.date.today().isoformat()
    CHINA_DIR.mkdir(parents=True, exist_ok=True)
    APPLE_DIR.mkdir(parents=True, exist_ok=True)
    MIHOMO_CHINA_DIR.mkdir(parents=True, exist_ok=True)
    MIHOMO_APPLE_DIR.mkdir(parents=True, exist_ok=True)

    opener = build_opener(args.proxy)
    cn_exacts, cn_suffixes = build_china_data(opener)
    ap_cdn_sufs, ap_icloud_sufs, ap_exacts = build_apple_data(opener)

    china_list = write_china_list(today)
    china_domain_list, cd_e, cd_s = write_china_domain_list(today, cn_exacts, cn_suffixes)
    apple_list, ap_e, ap_s = write_apple_list(today, ap_cdn_sufs, ap_icloud_sufs, ap_exacts)
    mihomo_china_list, mc_total = write_mihomo_china_list(today, cn_exacts, cn_suffixes)
    mihomo_apple_list, ma_total = write_mihomo_apple_list(today, ap_cdn_sufs, ap_icloud_sufs, ap_exacts)

    print(f"Wrote {china_list}")
    print(f"Wrote {china_domain_list} ({cd_e} exact + {cd_s} suffix)")
    print(f"Wrote {apple_list} ({ap_e} exact + {ap_s} suffix)")
    print(f"Wrote {mihomo_china_list} ({mc_total} entries)")
    print(f"Wrote {mihomo_apple_list} ({ma_total} entries)")

    verify_outputs(china_list, china_domain_list, apple_list, mihomo_china_list, mihomo_apple_list)
    return 0


if __name__ == "__main__":
    sys.exit(main())

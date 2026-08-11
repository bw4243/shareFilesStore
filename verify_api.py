#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Filez 网盘接口文档实测验证脚本
对照 `Filez网盘-接口文档.md` 逐项验证真实请求是否正确。

用法:
    python verify_api.py config.json

依赖: requests, cryptography
"""
import base64
import json
import sys

import requests
from cryptography.hazmat.primitives.serialization import load_der_public_key
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend

# ---------- 报告 ----------
PASS = []
FAIL = []
WARN = []


def report(name, ok, detail=""):
    tag = "PASS" if ok else "FAIL"
    (PASS if ok else FAIL).append(name)
    print(f"[{tag}] {name} {detail}")


def warn(name, detail):
    WARN.append(name)
    print(f"[WARN] {name} {detail}")


# ---------- 配置 ----------
def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for key in ("base_url", "account", "password", "entcode"):
        if key not in cfg or cfg[key] in ("", "你的手机号/邮箱/登录名", "你的明文密码"):
            raise SystemExit(f"config 缺少或未填写字段: {key}")
    return cfg


def rsa_encrypt(public_key_der_b64, plaintext_password):
    """按文档 1.1/1.2: 用 DER base64 公钥做 RSA-PKCS1v1.5 加密, 输出 base64."""
    der = base64.b64decode(public_key_der_b64)
    pub = load_der_public_key(der, default_backend())
    cipher = pub.encrypt(
        plaintext_password.encode("utf-8"),
        padding.PKCS1v15(),
    )
    return base64.b64encode(cipher).decode("ascii")


def main():
    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else "config.json")
    base = cfg["base_url"].rstrip("/")
    s = requests.Session()
    # 绕过本机代理(Clash 等会劫持内部域名导致 TLS 失败), 直连内网服务器
    s.trust_env = False
    s.headers["User-Agent"] = "Mozilla/5.0"

    # ---------- 1.1 获取公钥 ----------
    print("\n=== 1.1 获取 RSA 公钥 ===")
    pubkey = None
    url = f"{base}/v2/config/noAuth/get_publickey"
    try:
        r = s.get(url, params={"entcode": cfg["entcode"]}, timeout=20)
        report("GET get_publickey HTTP200", r.status_code == 200, f"-> {r.status_code}")
        data = r.json()
        pubkey = data.get("public_key")
        report("响应含 public_key", bool(pubkey))
        if pubkey:
            try:
                der = base64.b64decode(pubkey)
                k = load_der_public_key(der, default_backend())
                report("public_key 可解析为 RSA 公钥", k.key_size in (1024, 2048, 4096),
                       f"(key_size={k.key_size})")
            except Exception as e:
                report("public_key 可解析为 RSA 公钥", False, f"err={e}")
    except Exception as e:
        report("GET get_publickey HTTP200", False, f"err={e}")

    # ---------- 1.2 登录 ----------
    print("\n=== 1.2 登录 login_new_encrypt ===")
    enc_pwd = None
    pubkey = locals().get("pubkey")
    session_ok = False
    if pubkey:
        try:
            enc_pwd = rsa_encrypt(pubkey, cfg["password"])
            report("RSA-PKCS1v1.5 加密密码", True)
        except Exception as e:
            report("RSA-PKCS1v1.5 加密密码", False, f"err={e}")

    if enc_pwd:
        login_url = f"{base}/v2/user/login_new_encrypt"
        form = {
            "loginType": "0",
            "loginkey": cfg["account"],
            "password": enc_pwd,
            "auto_login": "false",
            "rem_pwd": "false",
            "uuid": "verify-script",
            "device_name": "verify-script",
            "h5_login": "false",
        }
        try:
            r = s.post(login_url, data=form, timeout=30)
            report("POST login HTTP200", r.status_code == 200, f"-> {r.status_code}")
            ct = r.headers.get("Content-Type", "")
            try:
                body = r.json()
            except Exception:
                body = None
            sess = None
            uid = None
            if isinstance(body, dict):
                sess = body.get("X-LENOVO-SESS-ID")
                uid = body.get("uid")
            report("响应直接为用户对象(无 code 包装)", body is not None and "code" not in body)
            report("存在 X-LENOVO-SESS-ID", bool(sess), f"(sess={str(sess)[:40]})")
            report("存在 uid", bool(uid), f"(uid={uid})")
            if not sess:
                # 打错时往往带 code/msg
                report("登录失败时有可读错误", isinstance(body, dict) and ("code" in body or "msg" in body),
                       f"body={json.dumps(body, ensure_ascii=False)[:200]}")
            else:
                s.cookies.set("X-LENOVO-SESS-ID", sess, domain="pan.czmetro.net.cn")
                session_ok = True
        except Exception as e:
            report("POST login HTTP200", False, f"err={e}")

    # ---------- 2.1 列根目录 ----------
    print("\n=== 2.1 列根目录 ===")
    if session_ok:
        meta_url = f"{base}/v2/metadata/databox"
        # 不传 neid/nsid 即列根目录; 文档第4节写死的 neid/nsid 属于另一账号(蔡杰), 当前账号不可用
        params = {
            "path_type": "self",
            "limit": 50,
            "offset": 0,
        }
        content = []
        try:
            r = s.get(meta_url, params=params, timeout=30)
            report("GET metadata/databox HTTP200", r.status_code == 200, f"-> {r.status_code}")
            body = r.json()
            content = body.get("content") if isinstance(body, dict) else None
            report("响应含 content 数组", isinstance(content, list), f"(len={len(content) if isinstance(content, list) else '?'})")
            if isinstance(content, list) and content:
                first = content[0]
                report("条目用 file_name 字段", bool(first.get("file_name")),
                       f"(file_name={first.get('file_name')!r})")
                report("条目含 neid/nsid/is_dir/bytes/path",
                       all(first.get(k) is not None for k in ("neid", "nsid", "is_dir", "bytes", "path")),
                       f"(neid={first.get('neid')}, nsid={first.get('nsid')}, bytes={first.get('bytes')})")
                names = [c.get("file_name") for c in content if isinstance(c, dict)]
                print(f"      根目录前若干项: {names[:8]}")
        except Exception as e:
            report("GET metadata/databox HTTP200", False, f"err={e}")
    else:
        warn("跳过 2.1", "无有效会话，登录未成功")

    # ---------- 2.2 下载测试 ----------
    print("\n=== 2.2 下载 dl_router ===")
    if session_ok:
        # 递归(最深4层)找第一个普通文件做下载测试; 根目录及子目录多为目录
        def find_file(neid, nsid, depth=0):
            if depth > 4:
                return None
            try:
                c = s.get(meta_url, params={"path_type": "self", "neid": neid, "nsid": nsid,
                                            "limit": 50, "offset": 0}, timeout=30).json().get("content", [])
            except Exception:
                return None
            for it in c:
                if isinstance(it, dict) and not it.get("is_dir"):
                    return it
            for it in c:
                if isinstance(it, dict) and it.get("is_dir"):
                    r2 = find_file(it["neid"], it.get("nsid"), depth + 1)
                    if r2:
                        return r2
            return None

        file_item = find_file("1292417168218001409", "28946", 1)
        if not file_item:
            warn("2.2 下载", "未找到可下载的普通文件，跳过下载测试")
        else:
            try:
                dl_url = f"{base}/v2/dl_router/databox"
                dl_params = {
                    "neid": file_item["neid"],
                    "nsid": file_item.get("nsid"),
                    "path_type": "self",
                }
                r = s.get(dl_url, params=dl_params, timeout=60, stream=True)
                report("GET dl_router HTTP200", r.status_code in (200, 206), f"-> {r.status_code}")
                ct = r.headers.get("Content-Type", "")
                report("返回文件流(非 JSON)", "json" not in ct.lower(), f"(Content-Type={ct})")
                chunk = next(r.iter_content(64), b"")
                report("可读到 bytes", len(chunk) > 0, f"(read {len(chunk)} bytes, file={file_item['file_name']})")
                r.close()
            except Exception as e:
                report("GET dl_router HTTP200", False, f"err={e}")
    else:
        warn("跳过 2.2", "无有效会话，登录未成功")

    # ---------- 汇总 ----------
    print("\n=== 汇总 ===")
    print(f"PASS: {len(PASS)}  FAIL: {len(FAIL)}  WARN: {len(WARN)}")
    if FAIL:
        print("FAILED 项:")
        for n in FAIL:
            print("  -", n)
    if WARN:
        print("WARN 项:")
        for n in WARN:
            print("  -", n)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
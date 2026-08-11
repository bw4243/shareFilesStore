# Filez 企业网盘接口文档

> 目标：联想企业网盘 Lenovo Filez（常州地铁私有化部署）
> 服务器：`https://pan.czmetro.net.cn`
> 逆向日期：2026-08-10/11 ｜ 客户端版本：10.1.0（Mac）
> 配套项目：`~/Documents/桌面整理助手/地铁日常/filez-local-drive/`

---

## 1. 登录鉴权

### 1.1 获取 RSA 公钥
```
GET https://pan.czmetro.net.cn/v2/config/noAuth/get_publickey
```
- 方法：**GET**（POST 会 405）
- 可选参数：`entcode=private`
- 响应：`{"public_key": "<DER base64 公钥，1024位 RSA>"}`

### 1.2 登录
```
POST https://pan.czmetro.net.cn/v2/user/login_new_encrypt
Content-Type: application/x-www-form-urlencoded
```
| 参数 | 说明 |
|------|------|
| `loginType` | `0`=账号登录 |
| `loginkey` | **= 账号本身**（手机号/邮箱/登录名）⚠️ 不是随机密钥 |
| `password` | RSA-PKCS1v1.5 加密后的密码（base64），用 1.1 的公钥 |
| `captcha` | 验证码（密码错 3 次后必填，`bad captcha` 错误） |
| `auto_login` / `rem_pwd` | `false` |
| `uuid` | 设备 UUID |
| `device_name` | 设备名 |
| `h5_login` | `false` |

**成功响应**：HTTP 200，**直接返回用户对象**（无 `code:200` 包装）：
```json
{
  "user_name": "蔡杰", "uid": 1009835, "quota": 214748364800,
  "X-LENOVO-SESS-ID": "<session_id>", "email": "...", ...
}
```
- 会话凭证在 **`X-LENOVO-SESS-ID`** 字段（格式：`md5_1_uid_app1`）
- 判断成功：存在 `X-LENOVO-SESS-ID` 或 `uid` 字段

**常见错误**：
| HTTP | code | 含义 |
|------|------|------|
| 400 | `does_not_match_the_password` | 账号与密码不匹配 |
| 403 | `bad captcha` | 需要/错误验证码（密码错误 ≥3 次触发） |
| 400 | `error_param_required_not_exist` | 缺参数 |

### 1.3 后续请求鉴权
**Cookie 鉴权**（不是 Bearer）：
```
Cookie: X-LENOVO-SESS-ID=<session_id>
```
- 会话会过期（返回 `Invalid session` / 401 时需重新登录）
- 登录页前端还有 SSO 路径：`/v2/gl/entlogin/get` → 联想官方 `mulde.elbe.lenovows.com`（企业 AD 场景）

---

## 2. 文件接口

### 2.1 列目录
```
GET /v2/metadata/databox?path_type=self&neid=<目录neid>&nsid=<nsid>&limit=50&offset=0&include_deleted=false
```
- `path_type`：`self`=个人空间、`ent`=企业空间（个人文件用 self）
- ⚠️ **列根目录时不传 `neid`/`nsid`**（实测 2026-08-11）：`neid`/`nsid` 是账号级，写死别人的值会返回 `404 source not found`。根目录：`GET /v2/metadata/databox?path_type=self&limit=50&offset=0`
- 响应：`content` 数组，每个条目：
  | 字段 | 说明 |
  |------|------|
  | `file_name` | **文件名**（注意不是 `name`，`name` 为空） |
  | `is_dir` | 是否目录 |
  | `bytes` | 文件大小（字节） |
  | `neid` | 文件/目录 ID（下次列子目录或下载用） |
  | `nsid` | 空间 ID |
  | `path` | 完整路径 |
  | `modified` | 修改时间 |

### 2.2 下载文件
```
GET /v2/dl_router/databox?neid=<文件neid>&nsid=<nsid>&path_type=self
```
- **直接返回文件流**（无需先查 metadata，无需二次跳转）
- 支持 Range 请求
- ⚠️ 注意：`/v2/delivery/metadata`、`/v2/delivery/data` 是**外链下载**接口（`delivery not found`），普通文件下载不走它们

### 2.3 其他已知接口（未全部实测）
| 接口 | 用途 |
|------|------|
| `POST /v2/fileops/create_folder/databox` | 建目录 |
| `POST /v2/fileops/auth_upload/databox` | 上传鉴权 |
| `/v2/delivery/auth_upload` | 分片上传申请 |
| `/v2/delivery/chunked_upload` | 分片上传 |
| `/v2/delivery/commit_chunked` | 提交分片 |
| `/v2/commit_chunked_upload/commit/databox` | 分片提交 |
| `GET /v2/user/info/get` | 用户信息 |
| `GET /v2/delivery/history` | 外链历史 |
| `GET /v2/auth/list_by_resource` | 权限列表 |

---

## 3. 本机"记住密码"解密（自动登录用）

- 存储：`~/Library/Application Support/Lenovo Filez_Jay-MacBook/zBox_private/WebLocalCache/WebLocalCache.db`
- 表 `LDKeyValueModel`，键 `accountInfoForClient`：
  ```json
  {"account":"13952987993","password":"<AES密文base64>","autoLogin":true,...}
  ```
- 解密：**AES-128-ECB，密钥 `01234567890bunny`**（从二进制逆向）
- 用途：`filez_login_cached.py` 无需手动输入密码即可自动登录

---

## 4. 已知环境参数

| 项 | 值 |
|----|----|
| 个人空间根 neid | `1292413834446770177` ⚠️ 见下方说明 |
| 个人空间根 nsid | `29554` ⚠️ 见下方说明 |
| 当前用户 | 蔡杰（uid=1009835，quota 200GB，已用 ~106GB） |
| 根目录内容 | 分时数据 / 分时数据-沪深 / 分时数据-指数 / 分时数据-可转债 / 分时数据-京市 |
| WebDAV | ❌ 不支持（`/dav/` 返回 405），必须走 API |
| 开放 SDK | 有 `filez-python-sdk`（OAuth 模式，需企业 app_key，不适用于普通账号） |

> **⚠️ 根 neid/nsid 需复核（2026-08-11 实测纠错）**
>
> 上方 `1292413834446770177 / 29554` 是文档作者其账号记录的环境值。用**其他账号**（实测 uid=1009629，user_name=白文）以这两个值请求列目录，返回 `404 source not found`（源文件/文件夹不存在）。
>
> **根目录 neid/nsid 是账号级、非全局**：每个账号不同，且不能直接套用。正确做法是**列自己的根目录时不传 `neid`/`nsid`**：
> ```
> GET /v2/metadata/databox?path_type=self&limit=50&offset=0   # 即返回该账号根目录
> ```
> 实测当前账号根目录第一项：`file_name=分时数据-可转债`，`neid=1292417168218001409`，`nsid=28946`。
> 若文档中的 `1292413834446770177 / 29554` 确属蔡杰账号，需用蔡杰账号登录后复核确认，目前**未证实**。

---

## 5. 本地盘方案（本项目实现）

| 组件 | 说明 |
|------|------|
| `filez_login_cached.py` | 自动登录：读缓存 → AES 解密密码 → RSA 加密 → 登录 → 存 token |
| `filez_api.py` | API 封装：`list_dir_by_neid` / `download` / `upload` / `create_folder` |
| `webdav_server.py` | wsgidav 自定义 provider，把个人空间映射为 WebDAV（127.0.0.1:8081） |
| 挂载 | `/sbin/mount_webdav -S "http://127.0.0.1:8081/" ~/Desktop/Filez网盘` |
| 常驻 | launchd：`~/Library/LaunchAgents/com.tsaijay.filez-webdav.plist` |
| token | `~/.filez_token.json` |

### 常用命令
```bash
# 刷新登录（token 过期时）
cd ~/Documents/桌面整理助手/地铁日常/filez-local-drive && python3 filez_login_cached.py

# 重启服务（如未自启）
launchctl load ~/Library/LaunchAgents/com.tsaijay.filez-webdav.plist

# 重新挂载桌面（重启电脑后）
mkdir -p ~/Desktop/Filez网盘 && /sbin/mount_webdav -S "http://127.0.0.1:8081/" ~/Desktop/Filez网盘
```

---

*本机服务仅监听 127.0.0.1；会话凭证与密码属敏感信息，请勿外传。*

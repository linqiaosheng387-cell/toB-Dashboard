# toB-Dashboard 服务器部署文档（华为云 HCE / EulerOS）

> 适用系统：Huawei Cloud EulerOS（HCE，ID: hce），RHEL/CentOS 系，命令用 `yum`/`dnf` 均可（本文统一用 `yum`）。
> 服务器公网 IP：`110.238.74.224`
> 技术栈：FastAPI（后端，单应用）+ React/Vite（前端，打包静态文件）

---

## 一、部署架构（先看懂这张图）

```
                         华为云 ECS 110.238.74.224
  B端客户浏览器
       │  http://110.238.74.224:7171  （对外开 7171，正式上线后改 HTTPS）
       ▼
 ┌─────────────────────────────────────────────┐
 │                  Nginx                       │
 │  location /        → 前端静态文件 dist        │
 │  location /api/    → 反向代理到 127.0.0.1:6563│
 └───────────────┬─────────────────────────────┘
                 │  仅本机内部通信，不对公网暴露
                 ▼
       FastAPI（uvicorn）监听 127.0.0.1:6563
                 │
                 ▼
   远程数据库（公司库，均为 IP:63306，见 port/.env）
```

### 为什么不需要"两个对外端口"，且一定要用反向代理

- 本地开发时前端跑在 Vite 的 8685 端口；**生产环境前端是 `npm run build` 打出来的静态文件，由 Nginx 直接托管，不再运行 Vite，所以没有"前端端口"**。
- 对外只暴露 Nginx 一个入口（7171，后续上 HTTPS）。后端 6563 只监听 `127.0.0.1`，公网和安全组都访问不到，攻击者无法直接打后端，这是 B 端系统的标准做法。
- 前端通过同源相对路径 `/api/v1` 调后端，由 Nginx 转发，**天然不存在跨域问题，也不用在代码里写死公网 IP**。

### 端口规划（最终建议，照此执行即可）

| 端口 | 用途 | 是否对公网开放 |
|---|---|---|
| 22 | SSH 远程登录 | 开放（建议后续改密钥登录） |
| 7171 | Nginx（HTTP，非标准端口，访问 URL 必须带 :7171） | 开放 |
| 443 | Nginx（HTTPS，正式上线） | 上线证书后开放 |
| 6563 | FastAPI 后端 | **不开放**，仅本机 127.0.0.1 |

---

## 二、本地代码改动（已完成，此处记录改了什么）

以下改动已在本地代码完成并重新打包，**无需再改**，列出来便于你理解和评审：

1. **前端后端地址改为相对路径**（两处，原本写死 `http://127.0.0.1:6563/api/v1`）：
   - `frontend/src/services/managementApi.ts`
   - `frontend/src/features/overview/service.ts`

   均改为默认 `"/api/v1"`，生产由 Nginx 同源转发。

2. **`frontend/vite.config.ts` 增加本地开发代理**：把本地开发时的 `/api` 请求转发到 `http://127.0.0.1:6563`，保证改完后本地开发依然能连后端。

3. **`port/.env` 增加 `MGMT_TOKEN_SECRET`（随机 48 位字符串）**：替换代码里的默认弱密钥，用于登录 Token 签名。注意：更换后所有已登录账号需重新登录。

4. **已重新执行 `npm run build`**，最新产物在 `frontend/dist/`。

### 两个必须知道的"不要做"

- **`backend/app.py` 不要改**，尤其不要把 `HOST = "127.0.0.1"` 改成 `0.0.0.0`。保持只监听本机，才能确保后端不直接暴露。
- **后端只能用单进程（单 worker）**。应用在启动时会拉起充值/订单/数据总览的后台定时同步任务（见 `main.py` 的 `lifespan`），如果用 gunicorn 多 worker，会重复启动多份同步任务、重复抽数。本文的 systemd 方案就是单进程，直接照做即可。

---

## 三、把代码上传到服务器

### 1. 服务器上创建项目目录

SSH 登录服务器后执行：

```bash
mkdir -p /opt/tob-dashboard
```

### 2. 上传（Windows 推荐 WinSCP，图形化最简单）

用 WinSCP 登录 `110.238.74.224`，把本地项目内容拖到 `/opt/tob-dashboard/`。

**需要上传的目录/文件**：`backend/`、`frontend/`（主要是里面的 `dist/`）、`port/`（含关键的 `.env`）、`SQL/`、`接口文档.md`、`README.md` 等。

**不要上传（体积大且服务器不需要）**：

- `node_modules/`（服务器不装 Node，前端用本地打好的 dist）
- `.venv/`（虚拟环境在服务器上重新建）
- `.git/`、`__pycache__/`、`backend/backend.log*`

> 提示：`.env` 是点开头的隐藏文件，WinSCP 默认会显示；务必确认 `port/.env` 已上传，否则后端读不到配置。

上传后目录结构应为：

```
/opt/tob-dashboard/
├── backend/
├── frontend/dist/
├── port/.env
└── ...
```

### 3. 保护好含密码的配置文件

```bash
chmod 600 /opt/tob-dashboard/port/.env
```

---

## 四、服务器环境准备

### 1. 更新系统并安装基础工具

```bash
yum clean all && yum makecache
yum install -y wget tar curl gcc make
```

### 2. 编译安装 Python 3.11（系统自带 3.9 不满足项目语法）

项目代码使用了 `str | None` 这类 Python 3.10+ 语法，HCE 自带的 Python 3.9 无法运行，因此编译安装 3.11（用 `altinstall`，不覆盖系统 Python）。

安装编译依赖：

```bash
yum install -y zlib-devel bzip2-devel openssl-devel ncurses-devel \
  sqlite-devel readline-devel gdbm-devel xz-devel libffi-devel \
  tk-devel libuuid-devel
```

下载（用华为云镜像，速度快）并编译：

```bash
cd /usr/local/src
wget https://repo.huaweicloud.com/python/3.11.9/Python-3.11.9.tgz
tar -xzf Python-3.11.9.tgz
cd Python-3.11.9
./configure --prefix=/usr/local/python3.11 --with-ensurepip=install
make -j$(nproc)
make altinstall
```

建立软链接并验证：

```bash
ln -sf /usr/local/python3.11/bin/python3.11 /usr/local/bin/python3.11
ln -sf /usr/local/python3.11/bin/pip3.11    /usr/local/bin/pip3.11
python3.11 --version
```

能看到 `Python 3.11.9` 即成功。

### 3. 安装 Nginx

```bash
yum install -y nginx
nginx -v
```

### 4. 创建 Python 虚拟环境并安装依赖

```bash
cd /opt/tob-dashboard
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -i https://repo.huaweicloud.com/repository/pypi/simple
pip install -r backend/management/requirements.txt \
  -i https://repo.huaweicloud.com/repository/pypi/simple
```

### 5. 测试远程数据库连通性（很关键，先确认再启动）

后端要连三个公司远程库，先确认本机能连通端口：

```bash
timeout 5 bash -c 'cat </dev/null >/dev/tcp/203.123.87.64/63306' && echo "MGMT库端口可达"
timeout 5 bash -c 'cat </dev/null >/dev/tcp/159.138.167.72/63306' && echo "GAC库端口可达"
```

- 如果提示不可达，**很可能是公司数据库设置了 IP 白名单**：需要联系 DBA/运维，把新服务器公网 IP `110.238.74.224` 加入数据库白名单后再继续。
- 另外确认 ECS 安全组出方向默认放行（华为云默认出方向全通，一般无需改动）。

---

## 五、用 systemd 托管后端（开机自启 + 崩溃自动重启）

创建服务文件：

```bash
cat > /etc/systemd/system/tob-dashboard.service <<'EOF'
[Unit]
Description=toB-Dashboard FastAPI Backend
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/tob-dashboard/backend
ExecStart=/opt/tob-dashboard/.venv/bin/python app.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF
```

启动并设置开机自启：

```bash
systemctl daemon-reload
systemctl enable --now tob-dashboard
systemctl status tob-dashboard
```

查看实时日志（确认已启动、后台同步任务开始运行）：

```bash
journalctl -u tob-dashboard -f
```

> 后端此时监听 `127.0.0.1:6563`。可在本机验证：`curl http://127.0.0.1:6563/docs` 有响应即正常（按 `Ctrl+C` 退出日志查看）。

---

## 六、配置 Nginx 反向代理

先确认 7171 端口没有被其他程序占用（命令没有任何输出即表示空闲、可用；若有输出需先确认占用程序或换端口）：

```bash
ss -ltnp | grep ':7171'
```

然后移走默认站点，避免冲突：

```bash
[ -f /etc/nginx/conf.d/default.conf ] && mv /etc/nginx/conf.d/default.conf /etc/nginx/conf.d/default.conf.bak
```

创建站点配置：

```bash
cat > /etc/nginx/conf.d/tob-dashboard.conf <<'EOF'
server {
    listen       7171;
    server_name  110.238.74.224;

    # 前端静态文件
    root   /opt/tob-dashboard/frontend/dist;
    index  index.html;

    # 静态资源缓存
    location /assets/ {
        expires 7d;
        add_header Cache-Control "public";
    }

    # 后端接口反向代理：保留原始 /api 路径转发到本机 6563
    location /api/ {
        proxy_pass http://127.0.0.1:6563;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # 导出 Excel 等操作可能较慢，适当放宽超时
        proxy_connect_timeout 30s;
        proxy_read_timeout    120s;
        proxy_send_timeout    120s;
    }

    # 前端页面兜底（本项目无前端路由，此配置已足够）
    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF
```

检查配置语法并重载：

```bash
nginx -t
systemctl enable nginx
systemctl restart nginx
```

> 说明：`proxy_pass http://127.0.0.1:6563;` 末尾不带路径，Nginx 会把完整的 `/api/v1/...` 原样传给后端，与后端路由前缀一致，无需额外 rewrite。

---

## 七、防火墙与安全组（双重放行，且只放该放的）

### 1. 华为云控制台 —— 安全组入方向

在 ECS 控制台找到该实例绑定的安全组，配置入方向规则：

| 协议 | 端口 | 来源 | 说明 |
|---|---|---|---|
| TCP | 22 | 受限 IP（建议） | SSH |
| TCP | 7171 | 0.0.0.0/0 | Nginx 反向代理（HTTP） |
| TCP | 443 | 0.0.0.0/0 | HTTPS（上证书时再加） |

**不要添加 6563 的入方向规则**，确保后端无法从公网直接访问。

### 2. 系统防火墙 firewalld（HCE 默认启用）

```bash
firewall-cmd --permanent --add-service=ssh
firewall-cmd --permanent --add-port=7171/tcp
firewall-cmd --reload
firewall-cmd --list-all
```

确认 6563 不在放行列表中。上线 HTTPS 时若仍用非标准端口（如 8443），执行 `firewall-cmd --permanent --add-port=8443/tcp && firewall-cmd --reload`；若改用标准 443，则执行 `firewall-cmd --permanent --add-service=https && firewall-cmd --reload`。

---

## 八、上线验证

1. 浏览器访问 `http://110.238.74.224:7171`，应出现登录页。
2. 用账号登录，依次打开数据总览、员工、订单、充值页面，确认数据加载正常。
3. 验证后端不外露：在本机（非服务器）执行，应连接失败/超时：

   ```bash
   curl http://110.238.74.224:6563
   ```

4. 测试导出 Excel，确认 Nginx 代理超时配置足够、文件能正常下载。
5. 查看后端日志确认定时同步任务正常：`journalctl -u tob-dashboard -f`。

---

## 九、安全加固与后续 HTTPS（B 端正式上线前务必做）

1. **尽快配置域名 + HTTPS**：申请一个域名解析到该 IP，使用华为云 SSL（SCM）或免费证书（Let's Encrypt/certbot），在 Nginx 配置 HTTPS（标准 443 或非标准 8443），并把当前 7171 的 HTTP 请求强制跳转到 HTTPS。HTTPS 后登录密码、Token 才不会在网络中明文传输。
2. **SSH 加固**：禁用密码登录、改用密钥对；可限制来源 IP；必要时更改默认 22 端口。
3. **安装 fail2ban** 防暴力破解，定期执行 `yum update` 打安全补丁。
4. **最小权限**：`port/.env` 保持 `600`；项目文件不要给无关账号写权限。
5. **SELinux 备注**：HCE 默认关闭 SELinux，本方案无需处理。若你手动开启了 SELinux，需额外执行 `setsebool -P httpd_can_network_connect 1`，否则 Nginx 无法反向代理到后端。

---

## 附：常用运维命令速查

```bash
# 后端
systemctl restart tob-dashboard      # 重启
systemctl status  tob-dashboard      # 状态
journalctl -u tob-dashboard -n 200   # 查看最近日志
journalctl -u tob-dashboard -f       # 实时日志

# Nginx
nginx -t                  # 检查配置
systemctl reload nginx    # 改配置后平滑重载
systemctl restart nginx   # 重启

# 防火墙
firewall-cmd --list-all
```

### 以后更新代码的流程

1. 本地改完代码；前端有改动则重新 `npm run build`。
2. 上传变更文件（后端代码 / 新的 `dist`）。
3. 若后端有变更：`systemctl restart tob-dashboard`；仅前端静态文件变更则无需重启任何服务（刷新浏览器即可，必要时清缓存）。

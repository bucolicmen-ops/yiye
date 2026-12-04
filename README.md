# 一页

一句话生成一个能打开、能点击、能记住数据的单页应用。按确定性规则打分验收，对话里切换历史版本，再接着改。

没有模型 Key 时，看板、个人主页、房贷月供会走内置示例页，刷新后项目仍在。

## 本地运行

```bash
cd frontend
npm install
npm run build
cd ..
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
uvicorn app:app --app-dir backend --host 0.0.0.0 --port 8000
```

打开 `http://127.0.0.1:8000`。

开发前端时另开一个终端：

```bash
cd frontend
npm run dev
```

Vite 会把 `/api` 代理到 `8000` 端口。

## 环境变量

见 `.env.example`。Key 只放在环境变量里，不要写进代码或提交 `.env`。

- `LLM_BASE_URL`：OpenAI 兼容接口，默认 DeepSeek
- `LLM_API_KEY`：为空时走示例页
- `LLM_MODEL`：模型名
- `DATA_DIR`：SQLite 目录
- `COOKIE_SECURE`：HTTPS 部署时设为 `1`
- `JOB_COOLDOWN_SEC`：同一工作区生成/修改的最小间隔秒数，默认 `2`
- `PORT`：监听端口，由托管平台注入

## 持久化

- 项目、对话、HTML 版本存在 `DATA_DIR/yiye.db`。服务监听 `0.0.0.0`，端口读 `PORT`。
- 部署时把 `DATA_DIR` 挂到持久卷（例如 `/data`）。写在容器临时层里，重启后数据会没。
- 生成出来的页面自己用 `localStorage` 记操作。预览接口加了内容安全策略，页面不能再请求外网。

## 部署

用仓库根目录的 Dockerfile。平台选 Zeabur 或 Railway，不要用没有磁盘的静态托管。

1. 仓库设为 public。
2. 新建服务，用 Dockerfile 构建。
3. 挂载持久卷到 `/data`，设置 `DATA_DIR=/data`。
4. 设置 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`COOKIE_SECURE=1`。
5. 用手机流量打开链接，走一遍：输入一句话、生成、预览、修改、刷新、新窗口打开分享页。

## 测试

```bash
cd backend
python3 -m unittest test_app.py
```

## 模块

- `backend/app.py`：接口和页面托管。监听 `0.0.0.0`，端口读 `PORT`。首轮并行两路赛马并打分择优
- `backend/db.py`：工作区、项目、对话、版本、分享链接。`/s/{token}` 打开选中的那一版，不需要工作区 cookie
- `backend/llm.py`：模型调用。超时或不合格页面会再试一次
- `backend/score.py`：打分。完整、可操作、能保存是最低线，达不到就不算生成成功
- `backend/mocks.py`、`backend/templates/`：示例页（视觉 / 交互两路；交互路看板带拖拽）
- `frontend/src`：工作台、对话里的版本卡片、右侧单页预览、回退和修改。预览用 `srcDoc` 沙箱（无 `allow-same-origin`），经 postMessage 把生成页 `localStorage` 托到壳，刷新可保留

## 技术栈

FastAPI、SQLite、React、Vite、TypeScript。浏览器和接口由同一个进程提供。

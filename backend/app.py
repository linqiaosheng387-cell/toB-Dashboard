"""
统一后端启动入口（整个系统只有这一个启动文件、一个端口）。

在任意目录运行：
    python app.py

它启动唯一的 FastAPI 应用（management.app.main:app），监听 6563 端口。
不同模块（management、recharge 等）只是分目录存放以保持代码规整，
它们在同一个进程、同一个应用里被 import 并挂载到统一的 /api/v1 路由下。
"""
import os
import sys

import uvicorn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 把 backend 目录加入模块搜索路径，使 management.app 与 recharge 都可被 import。
sys.path.insert(0, BASE_DIR)

HOST = "127.0.0.1"
PORT = 6563

if __name__ == "__main__":
    uvicorn.run("management.app.main:app", host=HOST, port=PORT, reload=False)

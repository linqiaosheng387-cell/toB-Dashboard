"""充值明细模块（recharge）。

代码物理上独立成包，仅为可读性与规整化；它不是独立服务，而是被
management 应用（management.app.main）在同一进程、同一端口（6563）内
import 并挂载到统一的 /api/v1 路由下。
"""

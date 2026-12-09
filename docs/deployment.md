# 启动、重置与公网部署

## 本地运行

安装Python 3.10以上版本，在项目目录运行 `python server.py`，打开 `http://127.0.0.1:8765`。Windows也可双击 `start_demo.cmd`。页面默认进入模拟用户“小禾”，登录认证未使用。

停止服务后运行 `python server.py --reset --init-only`，或运行 `reset_demo.cmd`，即可重建8笔模拟流水，总支出232元。再启动服务。重置会清除当前模拟数据，应在演示前使用。

运行 `python demo_check.py` 自动排练完整业务闭环。脚本使用临时数据库，依次验证初始化、AI分类、新增、人工复核、异常金额、未知词、预算与目标修改、服务重启后的持久化和重置恢复。证据输出命令为 `python demo_check.py --output evidence/demo_rehearsal.json`。

## Render部署配置

仓库提供 `render.yaml`。在自己的Render账户中创建Blueprint，连接公开仓库 `18787865114/qinghe-budget-assistant`，核对免费方案与部署Commit，创建服务。平台账户授权与服务创建完成后，使用实际分配的HTTPS网址验收。

也可手动创建Python Web Service，构建命令为 `python -m compileall -q server.py classifier.py`，启动命令为 `python server.py --host 0.0.0.0 --port $PORT`，健康检查路径为 `/api/health`。Render通过环境变量提供端口。课程提交版本应关闭自动部署，固定最终Commit。

免费方案的休眠、存储和额度以部署时的平台条款为准。SQLite位于实例文件系统，服务重建可能重新初始化模拟数据。公开实例中的模拟空间由访问者共享，可供教师复核流程。评审前应检查数据状态并保存所需演示证据。

## 在线验收

1. 从另一台设备打开实际HTTPS网址，核对首页和 `/api/health`。
2. 输入“咖啡店美式咖啡”和22元，查看建议后保存。
3. 修改类别并确认，核对预算和待复核数量。
4. 输入零金额与未知文本，核对异常提示。
5. 刷新页面，检查数据仍可查询。
6. 把实际网址、验收日期和评审有效期写入《在线演示说明》。默认身份为模拟用户“小禾”，账号密码未使用。

当前仓库包含部署配置，实际公网地址与有效期以创建成功后的在线验收记录为准。

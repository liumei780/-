# 单节点 Kubernetes 静态清单（仅静态校验，未实际部署）

当前环境没有可用的 Kubernetes context，`tests/check-k8s.py` 只做 YAML/跨资源/初始化脚本静态校验；**未在真实集群部署、未做集群持久化或重建验收**。

## 本店数据流（不再使用天池 CSV / 外部导入）

1. MySQL Deployment 将持久卷 `mysql-data-pvc` 挂载到 `/var/lib/mysql`，数据文件（订单、明细、行为、库存、配置、批次）全部保存在该 PVC 中。
2. MySQL 首次空卷启动时按顺序执行 ConfigMap `mysql-init-sql` 中的正式迁移：
   - `V001__schema.sql`、`V002__demo_seed.sql`、`V004`–`V011`（V003 为说明模板，不直接挂载）；
   - `V999__grants.sh` 从 `app-secret` 注入的环境变量（`DB_USER/DB_PASSWORD/ANALYTICS_DB_USER/ANALYTICS_DB_PASSWORD/REPL_PASSWORD`）创建账号与授权，口令不写入源码/ConfigMap。
   - 初始化后空库自动拥有角色、演示账号、8 分类、25 款在架商品（V008 固定编号/图片路径）与基础库存；不需要上传天池 CSV，也不存在外部基线发布任务。
3. 后端 Pod 通过 Kubernetes Service `mysql:3306` 读取/写入每日业务数据；后端不再挂载 `samples-pvc` 或 `/data/prepared`，也不依赖源码包外的导入文件。
4. 如需本店模拟百万样本：在新命名空间/新 `mysql-data-pvc` 上，可使用已交付且经过验证的本店一致备份恢复到 MySQL 卷（使用独立一次性 Job/容器执行 `mysqldump` 生成文件恢复），或在隔离环境运行 `scripts/generate_shop_history.py` 生成后导入；禁止把天池文件或旧 `TIANCHI` 样本作为本店数据，禁止覆盖已有数据卷。
5. 重建验收（具备真实集群后执行）：记录 MySQL Pod UID、PVC 绑定与 `SELECT COUNT(*) FROM daily_shop.shop_order` / 抽样订单号；删除 MySQL Pod 等待 Deployment 重建；确认 Pod UID 改变、PVC 不变、订单总数、抽样订单、旧单 24 缺失收款事实均保持不变。

## 清单

- `00-namespace.yaml`：命名空间 `daily-shop-lab`
- `01-config.yaml`：非敏感 ConfigMap + 占位 Secret（`mysql-root-secret` 仅注入 MySQL；`app-secret` 含 `DB_*`、`ANALYTICS_DB_*`、`REPL_PASSWORD`、`JWT_SECRET`）
- `02-storage.yaml`：仅保留 `mysql-data-pvc`（MySQL 持久卷）
- `04-mysql-init-configmap.yaml`：V001–V011 正式迁移 + `V999__grants.sh` 初始化授权脚本
- `05-mysql.yaml`：单库 MySQL（`REPLICA_ENABLED=false` 单库模式），挂载 `mysql-data-pvc` 与 `mysql-init-sql` 到 `/docker-entrypoint-initdb.d`
- `06-redis.yaml`：Redis
- `07-backend.yaml` / `08-frontend.yaml`：后端通过 Service 访问 MySQL，前端 Nginx 代理
- `09-ingress-optional.yaml`：可选 Ingress

## 静态检查

```bash
python tests/check-k8s.py
```

静态检查实际解析 MySQL Deployment 的 `/docker-entrypoint-initdb.d` 挂载、关联 ConfigMap、`V999__grants.sh` 键名与 `app-secret` 引用，并断言后端不存在 `samples-pvc`/`/data/prepared` 旧挂载。真正集群部署、PVC 重建与端口转发验收仍未执行。

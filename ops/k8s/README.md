# 单节点 Kubernetes 演示清单（静态校验，未实际部署）

当前机器 `kubectl config current-context` 未设置，下列清单已做 YAML 解析、跨资源引用、SQL 和挂载一致性校验，**未在集群执行**。

## 资源
- `00-namespace.yaml`：独立命名空间 `daily-shop-lab`
- `01-config.yaml`：非敏感配置 ConfigMap + 占位 Secret（部署前替换密码/JWT）
- `02-storage.yaml`：`samples-pvc`（样本目录）与 `mysql-data-pvc`（数据库目录）分离
- `03-sample-loader.yaml`：装载 Pod，用于 `kubectl cp` 上传 CSV/JSON 到 `/samples`
- `04-mysql-init-configmap.yaml`：V001–V004 初始化 SQL
- `05-mysql.yaml` / `06-redis.yaml`：单库 MySQL（`REPLICA_ENABLED=false`，单库模式）与 Redis
- `07-backend.yaml` / `08-frontend.yaml`：后端 Recreate 单副本、只读挂载 `/data/prepared`；Nginx 前端
- `09-ingress-optional.yaml`：可选 Ingress（需已有控制器）

## 部署步骤（具备本地集群后）
```bash
# 1. 确认本地实验 context，禁止切换他人集群
kubectl config current-context
kubectl get storageclass
# 2. 构建并加载镜像（kind/minikube 按各自方式 load）
docker build -t daily-shop-backend:1.0 backend
docker build -t daily-shop-frontend:1.0 frontend
# kind load docker-image daily-shop-backend:1.0 daily-shop-frontend:1.0
# 3. 应用清单
kubectl apply -f ops/k8s/00-namespace.yaml
kubectl apply -f ops/k8s/01-config.yaml
kubectl apply -f ops/k8s/02-storage.yaml
kubectl apply -f ops/k8s/04-mysql-init-configmap.yaml
kubectl apply -f ops/k8s/05-mysql.yaml
kubectl apply -f ops/k8s/06-redis.yaml
kubectl apply -f ops/k8s/03-sample-loader.yaml
kubectl -n daily-shop-lab wait --for=condition=Ready pod/sample-loader --timeout=180s
kubectl -n daily-shop-lab rollout status deployment/mysql --timeout=240s
# 4. 上传样本并校验 SHA-256（相对路径）
MSYS_NO_PATHCONV=1 kubectl -n daily-shop-lab cp data/prepared/tianchi_1m_seed20261208.csv sample-loader:/samples/
MSYS_NO_PATHCONV=1 kubectl -n daily-shop-lab cp data/prepared/tianchi-1m-20261208.json sample-loader:/samples/
sample=tianchi_1m_seed20261208.csv
local_hash=$(sha256sum "data/prepared/$sample" | awk '{print $1}')
pod_hash=$(MSYS_NO_PATHCONV=1 kubectl -n daily-shop-lab exec sample-loader -- sha256sum "/samples/$sample" | awk '{print $1}')
[ -n "$pod_hash" ] && [ "$local_hash" = "$pod_hash" ] || { echo "样本哈希不一致"; exit 1; }
kubectl -n daily-shop-lab delete pod sample-loader
# 5. 启动后端/前端
kubectl apply -f ops/k8s/07-backend.yaml
kubectl apply -f ops/k8s/08-frontend.yaml
kubectl -n daily-shop-lab rollout status deployment/backend --timeout=240s
kubectl -n daily-shop-lab rollout status deployment/frontend --timeout=180s
# 6. 端口转发并登录运营发布基线
kubectl -n daily-shop-lab port-forward svc/frontend 18080:80
```
## 持久化验收
1. 在实验环境创建订单，记录订单号与明细。
2. 记录 MySQL Pod UID 与 `mysql-data-pvc` 绑定卷。
3. 受控删除 MySQL Pod（Deployment 重建），等待新 Pod Ready。
4. 验收：Pod UID 改变、PVC 绑定不变、TIANCHI 仍 1,000,000、同笔订单仍可查。

## 静态检查
```bash
python -I -B tests/check-k8s.py
```


## 凭据与探针说明
- `mysql-root-secret` 仅注入 MySQL；应用 `app-secret` 不包含 root 密码。应用账号密码与 V003 初始化脚本保持一致；已有 PVC 修改密码需执行 `ALTER USER 'shop'@'%' IDENTIFIED BY ...` 与 `analytics_ro` 同步更新，不能只改 Secret。
- `CORS_ORIGINS` 为明确来源 `localhost:18080/127.0.0.1:18080`（端口转发），同源 Nginx 代理下无通配符与凭据冲突。
- readiness 访问 `/api/v1/health`（依赖主库），liveness 访问应用自存活 `/api/v1/health/live`，两者均免登录。

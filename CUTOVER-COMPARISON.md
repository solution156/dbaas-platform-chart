# So sánh cutover — chỉ hai bản render local

## Đầu vào và giới hạn

- Cũ: `helm template` của operator release `kb`, addon release `pg`, và Control Plane legacy release `platform`; namespace mặc định `dbaas-system`.
- Mới: umbrella release `platform`, `fixtures/postgresql-pilot.yaml`, cùng namespace.
- Đây **không phải** trạng thái Argo/Helm live. Không có bằng chứng ownership, annotation hoặc prune policy hiện tại. Addon cũ dùng versions và backup assets mặc định; ví dụ mới chỉ PG17 và tắt backup assets, nên hai bộ values không tương đương.

## So sánh

- **Workloads:** cả hai render 4 Deployment. API `platform-api` và Worker `platform-worker` giữ tên. Operator và dataprotection đổi `kb-kubeblocks*` thành `platform-kubeblocks*`; Service operator cũng đổi tương ứng. Namespace workload vẫn `dbaas-system` trong fixture.
- **Selectors:** API và Worker có selector không đổi. Operator đổi `app.kubernetes.io/instance: kb` thành `platform`, đồng thời Deployment/SA đổi tên. Không giả định có thể sửa trực tiếp immutable selector trên Deployment cũ.
- **Secret references:** API vẫn tham chiếu `api-db`, `api-tls`; Worker vẫn tham chiếu `worker-db`, mount read-only trong namespace release. Đây chỉ là tên giả, không kiểm Secret content, quyền DB hoặc TLS thực.
- **RBAC:** mỗi render có 40 Role/RoleBinding/ClusterRole/ClusterRoleBinding/ServiceAccount; 35 identity cũ không xuất hiện ở render mới và 35 identity mới được thêm, chủ yếu do prefix release `kb` → `platform`. Trong 5 identity chung, `kubeblocks-cluster-pod-role` giữ tên cluster-scoped nhưng label và `aggregationRule.clusterRoleSelectors` chuyển instance `kb` → `platform`; đây là thay đổi quyền thực tế cần review. Role/RoleBinding worker tại tenant namespace `tenant-one` và ServiceAccount worker giữ identity trong fixture.
- **Addon:** nhóm Addon/ClusterDefinition/ComponentDefinition/ComponentVersion/ActionSet/BackupPolicyTemplate: 23 resource cũ so với 3 resource mới; 20 identity không có trong mẫu mới, gồm cả 9 Addon do operator tạo ở render cũ, các version khác và backup assets. Không cho Argo prune các resource đó chỉ dựa vào phép so sánh này. Addon CR đã tồn tại live vẫn có thể được controller xử lý: trạng thái đó chưa kiểm.
- **Ownership:** tên cũ/mới và label release cho thấy khả năng đổi owner; render không xác định được owner live. Phải inventory Helm release, Argo tracking, shared cluster-scoped resources và kế hoạch adoption/prune trước cutover. Không sync đồng thời hai operator hay hai writer để thay ownership.

## Thứ tự cần thiết, chưa thực hiện

1. Kiểm pin/khả năng tương thích và kế hoạch vòng đời CRD/webhook riêng; chart operator và addon ở đây không đóng gói Helm `crds/`.
2. Chuẩn bị metadata DB và chạy migration tương thích như một bước được duyệt; xác minh trước khi bật API/worker.
3. Lập kế hoạch chuyển release/operator, tenant RBAC và Argo ownership không prune ngoài scope; chỉ sau đó chuyển writer theo thứ tự an toàn đã duyệt.
4. Tenant Cluster/DB/PVC và backup retention giữ vòng đời riêng, không thuộc Helm/Argo prune của umbrella. Kiểm phục hồi trước mọi thay đổi có rủi ro dữ liệu.

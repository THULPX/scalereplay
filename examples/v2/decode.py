import torch
import torch.nn.functional as F

torch.manual_seed(17)
k = torch.zeros(1, 4, 32, 64, device="cuda")
v = torch.zeros_like(k)
for i in range(16):
    q = torch.randn(1, 4, 1, 64, device="cuda")
    k[:, :, i : i + 1] = q
    v[:, :, i : i + 1] = q.sin()
    out = F.scaled_dot_product_attention(q, k[:, :, : i + 1], v[:, :, : i + 1])
print(i + 1, out.norm().item())

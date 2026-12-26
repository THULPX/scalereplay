import torch

torch.manual_seed(7)
x = torch.randn(128, 32, device="cuda")
gate = torch.randn(32, 4, device="cuda")
weights = torch.randn(4, 32, 64, device="cuda")
indices = (x @ gate).argmax(-1)
out = torch.empty(128, 64, device="cuda")
for i in range(4):
    mask = indices == i
    if mask.any().item():
        out[mask] = x[mask] @ weights[i]
print(indices.bincount().tolist(), out.sum().item())
assert torch.isfinite(out).all().item()

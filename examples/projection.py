"""An ordinary CUDA program. Run through the metadata launcher on this laptop."""

import torch

x = torch.empty((1024, 1024), device="cuda", dtype=torch.bfloat16)
weight = torch.empty((1024, 4096), device="cuda:0", dtype=torch.bfloat16)
for _ in range(32):
    logits = x @ weight
print(logits.shape)

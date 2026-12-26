import torch
from torch import nn

net = nn.Sequential(
    nn.Conv2d(3, 12, 3, padding=1),
    nn.BatchNorm2d(12),
    nn.GELU(),
    nn.AdaptiveAvgPool2d(1),
    nn.Flatten(),
    nn.Linear(12, 5),
).cuda()
opt = torch.optim.AdamW(net.parameters())
for step in range(3):
    x = torch.randn(8, 3, 32, 32, device="cuda")
    loss = nn.functional.cross_entropy(net(x), torch.arange(8, device="cuda") % 5)
    opt.zero_grad()
    loss.backward()
    opt.step()
    print(step, loss.item())
torch.save(net.state_dict(), "vision.pt")
net.load_state_dict(torch.load("vision.pt", map_location="cuda", weights_only=True))

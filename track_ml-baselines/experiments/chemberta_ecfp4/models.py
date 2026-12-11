"""Regression heads on frozen drug and protein vectors."""

import numpy as np
import torch
from torch import nn


class TwoTower(nn.Module):
    def __init__(self, drug_dim, protein_dim, hidden=256):
        super().__init__()

        def tower(dim):
            return nn.Sequential(
                nn.Linear(dim, hidden),
                nn.LayerNorm(hidden),
                nn.GELU(),
                nn.Dropout(0.15),
                nn.Linear(hidden, hidden),
            )

        self.drug, self.protein = tower(drug_dim), tower(protein_dim)
        self.output = nn.Sequential(
            nn.Linear(4 * hidden + 1, hidden),
            nn.GELU(),
            nn.Dropout(0.15),
            nn.Linear(hidden, 1),
        )

    def forward(self, drug, protein):
        a, b = self.drug(drug), self.protein(protein)
        similarity = (
            nn.functional.normalize(a, dim=-1) * nn.functional.normalize(b, dim=-1)
        ).sum(-1, keepdim=True)
        return self.output(
            torch.cat([a, b, (a - b).abs(), a * b, similarity], dim=-1)
        ).squeeze(-1)


class Fusion(nn.Module):
    def __init__(self, drug_dim, protein_dim, hidden=256):
        super().__init__()
        self.drug, self.protein = (
            nn.Linear(drug_dim, 4 * hidden),
            nn.Linear(protein_dim, 4 * hidden),
        )
        self.cls = nn.Parameter(torch.zeros(1, 1, hidden))
        self.position = nn.Parameter(torch.randn(1, 9, hidden) * 0.01)
        self.modality = nn.Parameter(torch.randn(1, 3, hidden) * 0.01)
        layer = nn.TransformerEncoderLayer(
            hidden,
            4,
            4 * hidden,
            dropout=0.1,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
        self.output = nn.Sequential(nn.LayerNorm(hidden), nn.Linear(hidden, 1))
        self.hidden = hidden

    def forward(self, drug, protein):
        d = self.drug(drug).reshape(-1, 4, self.hidden) + self.modality[:, 1:2]
        p = self.protein(protein).reshape(-1, 4, self.hidden) + self.modality[:, 2:3]
        cls = self.cls.expand(len(drug), -1, -1) + self.modality[:, 0:1]
        return self.output(
            self.encoder(torch.cat([cls, d, p], 1) + self.position)[:, 0]
        ).squeeze(-1)


def train_head(kind, train, valid, seed, device, epochs=45):
    torch.manual_seed(seed)
    np.random.seed(seed)
    drug, protein, y = train
    model = (TwoTower if kind == "two_tower" else Fusion)(
        drug.shape[1], protein.shape[1]
    ).to(device)
    mean, std = float(y.mean()), max(float(y.std()), 1e-8)
    dataset = torch.utils.data.TensorDataset(
        torch.from_numpy(drug),
        torch.from_numpy(protein),
        torch.from_numpy((y - mean) / std),
    )
    loader = torch.utils.data.DataLoader(dataset, batch_size=1024, shuffle=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0005, weight_decay=0.001)
    best, best_state, stale = float("inf"), None, 0
    history = []
    for epoch in range(1, epochs + 1):
        model.train()
        loss_sum = 0.0
        for d, p, target in loader:
            optimizer.zero_grad(set_to_none=True)
            loss = nn.functional.mse_loss(
                model(d.to(device), p.to(device)), target.to(device)
            )
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            loss_sum += loss.item() * len(target)
        predicted = predict(model, valid[0], valid[1], device, mean, std)
        val_mse = float(np.mean(((predicted - valid[2]) / std) ** 2))
        if not np.isfinite(val_mse):
            raise ValueError("Nonfinite validation loss")
        history.append(
            {"epoch": epoch, "train_mse": loss_sum / len(y), "valid_mse": val_mse}
        )
        print(kind, epoch, f"valid MSE {val_mse:.3f}", flush=True)
        if val_mse < best - 1e-5:
            best = val_mse
            best_state = {
                k: v.detach().cpu().clone() for k, v in model.state_dict().items()
            }
            stale = 0
        else:
            stale += 1
        if stale >= 5:
            break
    model.load_state_dict(best_state)
    return model, mean, std, history


def predict(model, drug, protein, device, mean, std):
    model.eval()
    parts = []
    with torch.inference_mode():
        for start in range(0, len(drug), 1024):
            value = model(
                torch.from_numpy(drug[start : start + 1024]).to(device),
                torch.from_numpy(protein[start : start + 1024]).to(device),
            )
            parts.append(value.cpu().numpy())
    return np.concatenate(parts) * std + mean

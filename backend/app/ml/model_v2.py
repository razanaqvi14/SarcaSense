"""SarcaSense-RNN v2: the tuned model from ml/notebooks/sarcasense-v2-research.ipynb.

Inference-only copy of the notebook's `SeqClassifier`. Parameter names match, so the
notebook's `rnn_v2/model.pt` state dict loads directly. Dropout layers are kept (they are
no-ops in eval mode) so the module layout is identical to training.
"""
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence


class SeqClassifier(nn.Module):
    def __init__(self, vocab_size: int, emb_dim: int, encoder: str = "bilstm_bigru", pooling: str = "attn",
                 hidden: int = 128, n_filters: int = 128, kernel_sizes=(2, 3, 4)):
        super().__init__()
        self.encoder, self.pooling = encoder, pooling
        self.embedding = nn.Embedding(vocab_size, emb_dim, padding_idx=0)
        self.emb_drop = nn.Dropout(0.0)
        if encoder == "cnn":
            self.convs = nn.ModuleList([nn.Conv1d(emb_dim, n_filters, k, padding=k // 2) for k in kernel_sizes])
            out_dim = n_filters * len(kernel_sizes)
        else:
            self.lstm = nn.LSTM(emb_dim, hidden, batch_first=True, bidirectional=True)
            if encoder == "bilstm_bigru":
                self.gru = nn.GRU(2 * hidden, hidden, batch_first=True, bidirectional=True)
            out_dim = 2 * hidden
        if pooling == "attn":
            self.attn = nn.Linear(out_dim, 1)
        self.drop = nn.Dropout(0.0)
        self.fc = nn.Linear(out_dim, 1)

    @staticmethod
    def _rnn(layer, x, lengths):
        # Packed, so the recurrent layers never read padding (as in training).
        p = pack_padded_sequence(x, lengths.cpu(), batch_first=True, enforce_sorted=False)
        out, h = layer(p)
        out, _ = pad_packed_sequence(out, batch_first=True, total_length=x.size(1))
        return out, h

    def forward_embeds(self, emb: torch.Tensor, mask: torch.Tensor):
        """Logits (and attention weights, if the model has attention) from word vectors."""
        lengths = mask.sum(1).clamp(min=1)
        if self.encoder == "cnn":
            h = emb.transpose(1, 2)
            feats = [F.relu(conv(h))[:, :, :emb.size(1)] for conv in self.convs]
            feats = [f.masked_fill(~mask.unsqueeze(1), -1e4).max(2).values for f in feats]
            return self.fc(self.drop(torch.cat(feats, 1))).squeeze(-1), None
        out, (h_n, _) = self._rnn(self.lstm, emb, lengths)
        last = torch.cat([h_n[-2], h_n[-1]], 1)
        if self.encoder == "bilstm_bigru":
            out, g_n = self._rnn(self.gru, out, lengths)
            last = torch.cat([g_n[-2], g_n[-1]], 1)
        m = mask.unsqueeze(-1).float()
        weights = None
        if self.pooling == "last":
            pooled = last
        elif self.pooling == "mean":
            pooled = (out * m).sum(1) / m.sum(1).clamp(min=1)
        elif self.pooling == "max":
            pooled = out.masked_fill(m == 0, -1e4).max(1).values
        else:
            scores = self.attn(out).squeeze(-1).masked_fill(~mask, -1e4)
            weights = torch.softmax(scores, 1)
            pooled = torch.bmm(weights.unsqueeze(1), out).squeeze(1)
        return self.fc(self.drop(pooled)).squeeze(-1), weights

    def forward(self, x: torch.Tensor):
        return self.forward_embeds(self.embedding(x), x != 0)

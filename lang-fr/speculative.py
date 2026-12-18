"""Greedy draft/teacher demo; teacher output is authoritative.
No sampling-equivalence or speed claim. Incompatible BPE -> teacher only.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np
import bpe
import gru_token as gru
import transformer as tr


def compatible(gtok, ttok, vg, vt):
    # Equal size alone is insufficient. Verify exact mapping and merges.
    return (vg == vt and gtok == ttok and
            gtok.get("vocab_size") == vg and
            set(gtok.get("expansions", {})) == {str(i) for i in range(vg)})


def greedy_verify(ids, max_new, context, vocab, verify, propose=None, k=4):
    """verify(sequence) returns causal logits (len(sequence), vocab).
    propose(prefix, count) is optional. Invalid draft -> disable it.
    Output is exactly greedy teacher within the stated context budget.
    """
    if k <= 0 or max_new < 0 or not ids or not all(0 <= i < vocab for i in ids):
        raise ValueError("invalid generation arguments")
    if len(ids) > context:
        raise ValueError("prompt exceeds context")
    out = list(ids)
    end = min(context, len(out) + max_new)
    accepted = proposed = steps = 0
    def checked(seq):
        z = np.asarray(verify(seq))
        if z.shape != (len(seq), vocab) or not np.isfinite(z).all():
            raise ValueError("invalid teacher logits")
        return z
    while len(out) < end:
        steps += 1
        count = min(k, end - len(out))
        draft = []
        if propose is not None:
            try:
                draft = list(propose(out.copy(), count))
                if len(draft) != count or any(not isinstance(i, (int, np.integer)) or not 0 <= i < vocab for i in draft):
                    raise ValueError("invalid draft")
            except (ValueError, IndexError, TimeoutError, FloatingPointError):
                draft = []
                propose = None
        proposed += len(draft)
        start = len(out)
        z = checked(out + draft)
        for i, token in enumerate(draft):
            if int(z[start - 1 + i].argmax()) != token:
                break
            out.append(int(token))
            accepted += 1
        if len(out) < end:
            out.append(int(z[len(out) - 1].argmax()))
    return out, dict(accepted=accepted, proposed=proposed, steps=steps)


def gru_proposer(P):
    def propose(prefix, count):
        h = np.zeros(P["Uz"].shape[0], np.float32)
        def advance(i, h):
            x = P["E"][i]
            z = gru.sigmoid(x @ P["Wz"] + h @ P["Uz"] + P["bz"])
            r = gru.sigmoid(x @ P["Wr"] + h @ P["Ur"] + P["br"])
            n = np.tanh(x @ P["Wn"] + (r * h) @ P["Un"] + P["bn"])
            return (1-z)*h+z*n
        for i in prefix:
            h = advance(i, h)
        out = []
        for _ in range(count):
            logits = h @ P["Wo"] + P["bo"]
            if not np.isfinite(logits).all():
                raise FloatingPointError("nonfinite draft")
            i = int(logits.argmax())
            out.append(i)
            h = advance(i, h)
        return out
    return propose


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--K", type=int, default=4)
    ap.add_argument("--max_new", type=int, default=20)
    ap.add_argument("--prompt", default="Le petit chat")
    args = ap.parse_args()
    TP, ttok, tmeta = tr.load_npz(Path("artifacts/transformer.npz"))
    V, T, d, L, H, F = (tmeta[x] for x in ("V","T","d","L","H","F"))
    draft = None
    try:
        GP, gtok, _ = gru.load_npz(Path("artifacts/gru_v512_0.npz"))
        vg = GP["E"].shape[0]
        if compatible(gtok, ttok, vg, V):
            draft = gru_proposer(GP)
    except (FileNotFoundError, ValueError, KeyError):
        pass  # verifier remains usable without the draft
    if draft is None:
        print("incompatible tokenizer -> verify-only mode")
    ids = bpe.encode(args.prompt, ttok)
    def verify(seq):
        return tr.forward(TP,np.asarray([seq],np.int64),T,d,L,H,F)[0]
    out, stats = greedy_verify(ids,args.max_new,T,V,verify,draft,args.K)
    print(stats)
    print("output:", bpe.decode(out,ttok,errors="replace")[:400])

if __name__ == "__main__":
    main()

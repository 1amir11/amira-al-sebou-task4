"""S1 / P9: automatic product-name cleaning, fully in code, offline, no data leaves the machine.

Pipeline (each step is code, nothing is edited by hand):
  1. rules       : Arabic letters, Arabic-Indic digits, number words (ست -> 6), glued digits, '+' spacing,
                   doubled letters, filler tokens ('ال' before a number, standalone 'ب'/'و').
  2. spelling    : token vocabulary learned from the data; a rare token is mapped to a frequent look-alike
                   (same first letter, similar length, SequenceMatcher >= 0.80). Colour/number tokens never change.
  3. similarity  : local model = char n-gram (2-4) TF-IDF + cosine, written in numpy.
  4. guards      : (a) attribute guard: family, colours, sizes and numbers must be identical
                       (stops لبني/روز, 30/50, صغير/كبير, شنطه/عرض merges);
                   (b) token guard: every content word in A needs a look-alike in B and vice versa
                       (stops "بلون بدون هيليم" -> "بلون هيليم", "كيلو ونص ملون" -> "كيلو ونص حمص").
  5. clustering  : greedy leader clustering by frequency (no chaining). Both guards pass and cos >= AUTO -> merged;
                   attribute guard passes and cos >= REVIEW but a word differs -> kept separate, sent to review.

Evaluation: the 30 labelled synthetic pairs from scripts/20_ai_match_test.py (not client data).
Outputs: outputs/50_product_name_map.csv (raw -> canonical + confidence), outputs/50_product_review.csv,
         outputs/50_eval_pairs.csv
Run: python scripts/50_product_names.py   (from TASK 4/)
"""
import ast
import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"
AUTO, REVIEW = 0.55, 0.65   # AUTO is low on purpose: the token guard is the strict judge

NUM_WORDS = {
    "واحد": 1, "واحده": 1, "اتنين": 2, "اثنين": 2, "تلات": 3, "تلاته": 3, "ثلاث": 3, "ثلاثه": 3, "اربع": 4,
    "اربعه": 4, "خمس": 5, "خمسه": 5, "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7, "تمن": 8, "تمانيه": 8,
    "ثمانيه": 8, "تسع": 9, "تسعه": 9, "عشر": 10, "عشره": 10, "اتناشر": 12, "عشرين": 20, "تلاتين": 30,
    "ثلاثين": 30, "اربعين": 40, "خمسين": 50, "ميه": 100, "مايه": 100,
}
# colour lexicon: value = colour group (Arabic/English synonyms of the SAME colour only)
COLOURS = {"لبني": "babyblue", "ازرق": "blue", "روز": "rose", "بينك": "pink", "وردي": "pink", "ابيض": "white",
           "بيضا": "white", "بيضاء": "white", "اسود": "black", "دهبي": "gold", "جولد": "gold", "فضي": "silver",
           "سيلفر": "silver", "بيج": "beige", "احمر": "red", "موف": "mauve", "بنفسجي": "purple", "اخضر": "green",
           "منت": "mint", "نبيتي": "burgundy", "اوف": "offwhite", "كشمير": "cashmere", "شفاف": "clear"}
# size words behave like attributes too (صغير != كبير)
SIZES = {"صغير": "S", "صغيره": "S", "كبير": "L", "كبيره": "L", "وسط": "M", "متوسط": "M"}
# family = what the item IS, from its first content word (prefix match after normalisation)
FAMILY = [("شنط", "bag"), ("عرض", "package"), ("توزيع", "favor"), ("كيس", "pouch"), ("اكياس", "pouch"),
          ("كياس", "pouch"), ("شمع", "candle"), ("بلون", "balloon"), ("سبح", "rosary"), ("كارت", "card"),
          ("طار", "frame"), ("تار", "frame"), ("هون", "mortar"), ("غربال", "sieve"), ("حمص", "filling"),
          ("ملبس", "filling"), ("سوداني", "filling"), ("شيكول", "chocolate"), ("شوكل", "chocolate"),
          ("لعب", "toy"), ("ستار", "curtain"), ("صني", "tray"), ("اسم", "name_tag"), ("تل", "tulle"),
          ("علب", "box"), ("بوكس", "box"), ("مجموع", "set"), ("دبدوب", "teddy"), ("بطاني", "blanket")]


def basic(s: str) -> str:
    s = str(s).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    s = re.sub(r"[ً-ْـ]", "", s)                          # tashkeel + tatweel
    s = re.sub("[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    s = s.replace("ذ", "د")                                               # Egyptian spelling: ذهبي == دهبي
    s = re.sub(r"(?<=\d)(?=[^\d\s.,])|(?<=[^\d\s.,])(?=\d)", " ", s)      # ٢حبل -> 2 حبل ; +25لولي -> + 25 لولي
    s = re.sub(r"[+\-/،,*()]", " + ", s)
    s = re.sub(r"([^\W\d_])\1+", r"\1", s)                                # فيونكهه -> فيونكه (letters only)
    out = []
    for w in s.split():
        w2 = w[2:] if w.startswith("ال") and w[2:] in NUM_WORDS else w    # التلاتين -> تلاتين
        if w2 in NUM_WORDS:
            out.append(str(NUM_WORDS[w2]))
        elif w in ("ال", "ب", "و", "+"):
            continue
        elif w.startswith("و") and w[1:].isdigit():
            out.append(w[1:])
        else:
            out.append(w)
    return " ".join(out)


def learn_spelling(names_weighted: Counter) -> dict:
    """Map rare tokens to a frequent look-alike. Learned from the data, not a hand-written dictionary."""
    tok = Counter()
    for n, w in names_weighted.items():
        for t in n.split():
            tok[t] += w
    protected = set(COLOURS) | set(SIZES) | set(NUM_WORDS)
    vocab = [t for t, _ in tok.most_common()]
    mapping = {}
    for i, t in enumerate(vocab):
        if len(t) < 4 or t.isdigit() or t in protected:
            continue
        for f in vocab[:i]:                                               # only more frequent tokens
            if f in mapping or f[0] != t[0] or abs(len(f) - len(t)) > 2 or f in protected or f.isdigit():
                continue
            if SequenceMatcher(None, t, f).ratio() >= 0.80:
                mapping[t] = f
                break
    return mapping


def attrs(n: str):
    toks = n.split()
    fam = "other"
    for t in toks[:2]:
        fam = next((v for k, v in FAMILY if t.startswith(k)), None)
        if fam:
            break
    fam = fam or ("other:" + (toks[0] if toks else ""))
    cols = frozenset(COLOURS[t[2:]] if t.startswith("ال") and t[2:] in COLOURS else COLOURS[t]
                     for t in toks if t in COLOURS or (t.startswith("ال") and t[2:] in COLOURS))
    sizes = frozenset(SIZES[t] for t in toks if t in SIZES)
    nums = frozenset(t for t in toks if t.replace(".", "").isdigit())
    return fam, cols, sizes, nums


def tfidf(texts):
    """char n-grams (2-4) inside word boundaries -> L2-normalised TF-IDF matrix (numpy, dense)."""
    grams = []
    for s in texts:
        g = Counter()
        for w in s.split():
            w = f" {w} "
            for k in (2, 3, 4):
                for i in range(len(w) - k + 1):
                    g[w[i:i + k]] += 1
        grams.append(g)
    vocab = {t: i for i, t in enumerate(sorted({t for g in grams for t in g}))}
    X = np.zeros((len(texts), len(vocab)), dtype=np.float32)
    for r, g in enumerate(grams):
        for t, c in g.items():
            X[r, vocab[t]] = 1 + np.log(c)
    idf = np.log((1 + len(texts)) / (1 + (X > 0).sum(0))) + 1
    X *= idf
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-12
    return X


def guard_ok(a, b):
    return a == b                                                         # (family, colours, sizes, numbers)


FILLER = {"عليه", "عليها", "فيه", "فيها", "جواه", "جواها", "مع", "من", "علي", "ع", "في"}


def content(n):
    out = set()
    for t in n.split():
        if t in COLOURS or t in SIZES or t.replace(".", "").isdigit() or t in FILLER:
            continue                                                      # attributes are judged by guard (a)
        for p in ("بال", "ال"):                                # not "ب": بلون != لون
            if t.startswith(p) and len(t) - len(p) >= 3:
                t = t[len(p):]
                break
        if t[2:] in COLOURS if t.startswith("ال") else False:
            continue
        out.add(t)
    return out


def tok_close(t, u):
    if t == u or min(len(t), len(u)) < 3:
        return t == u
    r = SequenceMatcher(None, t, u).ratio()
    return r >= 0.88 or (r >= 0.80 and t[0] == u[0])                     # ازازه != بزازه (different first letter)


def unmatched(a, b):
    """content words with no look-alike on the other side (both directions)."""
    ca, cb = content(a), content(b)
    return sum(not any(tok_close(t, u) for u in cb) for t in ca) + sum(not any(tok_close(u, t) for t in ca) for u in cb)


# ---------------- 1) evaluate on labelled synthetic pairs ----------------
src = (ROOT / "scripts" / "20_ai_match_test.py").read_text(encoding="utf-8")
PAIRS = ast.literal_eval(re.search(r"PAIRS = (\[.*?\n\])", src, re.S).group(1))


def decide(names, spell=None):
    normed = [basic(n) for n in names]
    if spell:
        normed = [" ".join(spell.get(t, t) for t in n.split()) for n in normed]
    X = tfidf(normed)
    return normed, X, [attrs(n) for n in normed]


eval_rows = []
for a, b, truth in PAIRS:
    (na, nb), X, (ga, gb) = decide([a, b])
    cos = float(X[0] @ X[1]) if na != nb else 1.0
    pred = guard_ok(ga, gb) and unmatched(na, nb) == 0 and cos >= AUTO
    eval_rows.append({"a": a, "b": b, "truth": truth, "norm_a": na, "norm_b": nb, "cosine": round(cos, 3),
                      "guard_ok": guard_ok(ga, gb), "unmatched_words": unmatched(na, nb), "pred_same": pred})
ev = pd.DataFrame(eval_rows)
tp = (ev.truth & ev.pred_same).sum()
fp = (~ev.truth & ev.pred_same).sum()
fn = (ev.truth & ~ev.pred_same).sum()
ev.to_csv(OUT / "50_eval_pairs.csv", index=False, encoding="utf-8")
print(f"EVAL (30 synthetic labelled pairs): accuracy {(ev.truth == ev.pred_same).mean():.0%} | "
      f"wrong merges (false positives) {fp} | missed merges {fn} | precision {tp / max(tp + fp, 1):.0%} "
      f"recall {tp / max(tp + fn, 1):.0%}")
for _, r in ev[ev.truth != ev.pred_same].iterrows():
    print(f"   miss: {r.a} | {r.b} | cos {r.cosine} guard {r.guard_ok}")

# ---------------- 2) apply to the client data ----------------
it = pd.read_csv(EX / "invoice_items.csv", dtype=str, keep_default_na=False)
it["line_total"] = pd.to_numeric(it["line_total"])
raw = it.groupby("product_name").agg(n_lines=("id", "size"), revenue=("line_total", "sum")).reset_index()
raw["basic"] = raw["product_name"].map(basic)
spell = learn_spelling(Counter(dict(zip(raw["basic"], raw["n_lines"]))))
raw["norm"] = raw["basic"].map(lambda n: " ".join(spell.get(t, t) for t in n.split()))
print(f"\nspelling map learned from data: {len(spell)} tokens, e.g. "
      + ", ".join(f"{k}->{v}" for k, v in list(spell.items())[:12]))

# group identical normalised strings first (rules level), then cluster the distinct normalised names
g = raw.groupby("norm").agg(n_lines=("n_lines", "sum"), revenue=("revenue", "sum")).reset_index()
g = g.sort_values(["n_lines", "revenue"], ascending=False).reset_index(drop=True)
X = tfidf(g["norm"].tolist())
A = [attrs(n) for n in g["norm"]]
S = X @ X.T
leader = np.full(len(g), -1)
conf = np.ones(len(g))
review = []
leaders = []
for i in range(len(g)):
    best, bc, near, nc = -1, 0.0, -1, 0.0
    for j in leaders:
        if not guard_ok(A[i], A[j]) or S[i, j] < AUTO:
            continue
        if S[i, j] > bc and unmatched(g.at[i, "norm"], g.at[j, "norm"]) == 0:
            best, bc = j, float(S[i, j])
        elif S[i, j] > nc:
            near, nc = j, float(S[i, j])
    if best >= 0:
        leader[i], conf[i] = best, bc
    else:
        leader[i] = i
        leaders.append(i)
        best, bc = near, nc
        if best >= 0 and bc >= REVIEW:
            review.append({"name": g.at[i, "norm"], "closest_canonical": g.at[best, "norm"], "cosine": round(bc, 3),
                           "n_lines": g.at[i, "n_lines"]})
g["leader_norm"] = [g.at[l, "norm"] for l in leader]
g["sim_conf"] = conf

m = raw.merge(g[["norm", "leader_norm", "sim_conf"]], on="norm")
# canonical display name = the most used RAW spelling inside the cluster
canon = (m.sort_values(["n_lines", "revenue"], ascending=False).groupby("leader_norm")["product_name"].first())
m["canonical_name"] = m["leader_norm"].map(canon)
m[["family", "colours", "sizes", "numbers"]] = m["norm"].apply(
    lambda n: pd.Series([attrs(n)[0], "|".join(sorted(attrs(n)[1])), "|".join(sorted(attrs(n)[2])),
                         "|".join(sorted(attrs(n)[3]))]))


def method(r):
    if r.product_name == r.canonical_name:
        return "canonical"
    if r.norm == r.leader_norm:
        return "rules" if r.basic == r.norm else "rules+spelling"
    return "similarity"


m["method"] = m.apply(method, axis=1)
m["confidence"] = np.where(m["method"] == "similarity", m["sim_conf"].round(3), 1.0)
m = m.drop(columns=["sim_conf", "leader_norm"]).sort_values(["canonical_name", "n_lines"], ascending=[True, False])
m.to_csv(OUT / "50_product_name_map.csv", index=False, encoding="utf-8")
m[["product_name", "canonical_name", "family", "colours", "method", "confidence"]].to_csv(
    OUT / "50_product_name_map_pg.csv", index=False, encoding="utf-8")       # for \copy into clean.product_name_map
pd.DataFrame(review).to_csv(OUT / "50_product_review.csv", index=False, encoding="utf-8")

print(f"\nraw names {len(m)} -> after rules {m['norm'].nunique()} -> canonical {m['canonical_name'].nunique()} "
      f"| lines renamed {m.loc[m['method'] != 'canonical', 'n_lines'].sum()} of {m['n_lines'].sum()}")
print(m["method"].value_counts().to_string())
print(f"review queue (same attributes, cos >= {REVIEW}, but a content word differs): {len(review)}")
print("\nsample similarity merges (lowest confidence first):")
print(m[m["method"] == "similarity"].sort_values("confidence").head(25)[["product_name", "canonical_name", "confidence"]]
      .to_string(index=False))

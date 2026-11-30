"""Phase 6 spike: can a small LOCAL model decide "same product?" reliably?

Test set = synthetic pairs written by hand in the style of the mentor's example
(not taken from the client data), each with the correct answer.
Pipeline under test:
  1) rules  : normalise Arabic letters, digits (٦ -> 6) and number words (ست -> 6)
  2) LLM    : local Ollama model judges only the pairs the rules could not settle
Prints accuracy for rules-only and rules+LLM.

Run: python scripts/20_ai_match_test.py [model]   (default qwen2.5:1.5b, Ollama must be running)
"""
import json
import re
import sys
import time
import urllib.request

MODEL = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5:1.5b"
OLLAMA = "http://localhost:11434/api/generate"

# (name_a, name_b, same_product?)
PAIRS = [
    ("عرض ال ٦ قطع", "عرض ست قطع", True),                 # mentor's example
    ("عرض ال 6 قطع", "عرض 6 قطعه", True),
    ("عرض ال ٣٠ شنطه", "عرض التلاتين شنطة", True),
    ("عرض ال 30 شنطه", "عرض ال 50 شنطه", False),
    ("شنطة يد مربع لبني", "شنطه يد مربعه لبنى", True),
    ("شنطة يد مربع لبني", "شنطة يد مربع روز", False),
    ("طارة صغيرة تاج", "طاره صغيره تاج", True),
    ("طارة صغيرة تاج", "طارة كبيرة تاج", False),
    ("كيس توزيع", "اكياس توزيع", True),
    ("كيس توزيع", "كيس شمع", False),
    ("سبحة 50 حباية", "سبحه خمسين حبايه", True),
    ("سبحة 50 حباية", "سبحة 100 حباية", False),
    ("كارت + ٢٥ لولي بينك", "كارت و25 لولي بينك", True),
    ("كارت + 25 لولي بينك", "كارت + 25 لولي روز", False),
    ("دبدوب صغير", "دبدوب كبير", False),
    ("دبدوب صغير", "دبدوب صغيّر", True),
    ("بطانية مواليد", "بطانيه مولود", True),
    ("بطانية مواليد", "فوطة مواليد", False),
    ("رضاعة زجاج", "رضاعه ازاز", True),
    ("رضاعة زجاج", "رضاعة بلاستيك", False),
    ("تل مطبوع", "تل مطبع", True),
    ("تل مطبوع", "تل سادة", False),
    ("علبة شيكولاتة ١٢ قطعة", "علبه شوكولاته 12 قطعه", True),
    ("علبة شيكولاتة 12 قطعة", "علبة شيكولاتة 24 قطعة", False),
    ("ستارة ابيض", "ستاره بيضاء", True),
    ("ستارة ابيض", "ستارة اسود", False),
    ("اسم خشب", "اسم خشب محفور", False),
    ("عرض الاربع قطع", "عرض ال ٤ قطع", True),
    ("مجموعة فراشات دهبي", "مجموعه فراشات ذهبي", True),
    ("مجموعة فراشات دهبي", "مجموعة فراشات فضي", False),
]

NUM_WORDS = {
    "واحد": 1, "اتنين": 2, "اثنين": 2, "تلات": 3, "تلاته": 3, "ثلاث": 3, "ثلاثه": 3, "اربع": 4, "اربعه": 4,
    "خمس": 5, "خمسه": 5, "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7, "تمن": 8, "تمانيه": 8, "ثمانيه": 8,
    "تسع": 9, "تسعه": 9, "عشر": 10, "عشره": 10, "اتناشر": 12, "عشرين": 20, "تلاتين": 30, "ثلاثين": 30,
    "اربعين": 40, "خمسين": 50, "ميه": 100, "مية": 100,
}


def norm(s: str) -> str:
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    s = re.sub(r"[ً-ْـ]", "", s)                       # tashkeel + tatweel
    s = re.sub("[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    s = re.sub(r"[+\-/،,]", " ", s)
    words = []
    for w in s.split():
        w2 = w[2:] if w.startswith("ال") and w[2:] in NUM_WORDS else w      # التلاتين -> تلاتين
        if w2 in NUM_WORDS:
            words.append(str(NUM_WORDS[w2]))
        elif w in ("ال", "و"):                                         # "عرض ال 6" / "كارت و25"
            continue
        elif w.startswith("و") and w[1:].isdigit():
            words.append(w[1:])
        else:
            words.append(w)
    return " ".join(words)


def ask_llm(a: str, b: str):
    prompt = (
        "You clean product names for an Egyptian baby-gift shop. Names are Egyptian Arabic, often misspelled.\n"
        "Decide if A and B are the SAME product (only spelling/wording differs) or DIFFERENT products.\n"
        "Different number, size, colour, material or type => DIFFERENT.\n"
        f"A: {a}\nB: {b}\n"
        'Answer ONLY JSON: {"same": true|false, "confidence": 0-1, "reason": "<few words>"}'
    )
    body = json.dumps({"model": MODEL, "prompt": prompt, "stream": False, "format": "json",
                       "options": {"temperature": 0}}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        out = json.loads(json.loads(r.read())["response"])
    return bool(out.get("same")), float(out.get("confidence", 0)), out.get("reason", "")


def main():
    rules_ok = full_ok = llm_calls = 0
    t0 = time.time()
    for a, b, truth in PAIRS:
        na, nb = norm(a), norm(b)
        if na == nb:                       # rules settle it: identical after normalisation
            rule_pred, src, conf, why = True, "rules", 1.0, "identical after normalisation"
        else:
            rule_pred, src = False, "llm"
        rules_ok += rule_pred == truth
        if src == "llm":
            pred, conf, why = ask_llm(na, nb)
            llm_calls += 1
        else:
            pred = rule_pred
        full_ok += pred == truth
        mark = "OK " if pred == truth else "XX "
        print(f"{mark}[{src:5}] {a}  |  {b}  -> same={pred} (truth={truth}, conf={conf:.2f}) {why}")
    n = len(PAIRS)
    print(f"\nmodel={MODEL} pairs={n} llm_calls={llm_calls} time={time.time() - t0:.0f}s")
    print(f"rules only      : {rules_ok}/{n} = {100 * rules_ok / n:.0f}%")
    print(f"rules + local AI: {full_ok}/{n} = {100 * full_ok / n:.0f}%")


if __name__ == "__main__":
    main()

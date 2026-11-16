#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_refs.py — 参照文献の照合ゲート（PubMed ＋ Crossref ＋ 確認済み台帳）

2026-09-08 の参照文献監査（全111記事・577文献 / 要対応193件）を受けて新設。
最重症は「誌名・巻・号・頁は実在論文と一致するのにタイトルだけ別物」＝
実在論文の書誌に架空タイトルを被せた**合成捏造**。これを機械的に検出する。

2026-11-16 改修（対象外分類の再点検を受けて）:
    旧版は書籍・ガイドライン・Web資料を照合前に「対象外」へ分類し、対象外はゲートの件数に
    入らなかった。そのため「教科書に存在しない章」「存在しないガイドライン」が素通りした。
    改修後は「対象外」という合格区分は無い。PubMed / Crossref で照合できない文献は、
    確認済み台帳（scripts/refs_ledger.csv）に載っているときだけ合格。載っていなければ不合格。
    章を名指しする書籍参照は、台帳に「章」と「頁」まで記録されていなければ合格にしない。
    章を名指ししない書籍全体の引用は、台帳に書名・版・出版社・年があれば合格（警告つき。2026-11-16 追加）。

使い方:
    python scripts/verify_refs.py topics/救急/DIC_診断と治療.html
    python scripts/verify_refs.py --all --out refs_report.csv
    python scripts/verify_refs.py --all --dry-run          # 通信せず抽出・分類・台帳の有無だけ
    python scripts/verify_refs.py <記事> --pmid-cache .refcache.json

モード:
    厳格（既定）       記事の全参照を検査し、1件でも不合格があれば止める。新規記事は必ずこれ。
    --changed-only    既存記事の部分訂正専用。基準（git HEAD の同じ記事、または --base の元ファイル）と比べて
                      追加・変更された参照だけを不合格判定の対象にする。変更していない参照の不合格は
                      「既存の不合格（未対応）」として件数つきで必ず表示し、0件でない限り全件合格とは表示しない。
                      参照番号の振り直し・空白や記号だけの差は「変更なし」、書誌の語が1つでも違えば「変更」。

判定（verdict 列）:
    OK          PubMed または Crossref で実在が確認でき、タイトル・誌名・年・巻号頁が一致 … 合格
    台帳OK      PubMed/Crossref では照合できないが、確認済み台帳に同じ表記で載っている … 合格
    台帳OK（書籍全体） 章を名指ししない書籍全体の引用で、台帳に書名・版・出版社・年の確認記録がある
                … 合格（ただし「書籍全体の引用（章・頁の特定を推奨）」の警告として必ず一覧に出す）
    合成疑い     記事のタイトルに一致する論文が無い（巻号頁が実在論文と一致する場合は★最重症）… 不合格
    書誌誤り     論文は実在するが、誌名/年/巻号頁/著者/題のいずれかが誤り … 不合格
    不在        どの検索でも候補ゼロ。文献として成立していない … 不合格
    台帳なし     PubMed/Crossref で照合できず、台帳にも無い … 不合格
    台帳不備     台帳にはあるが、必須項目（書籍の章・頁、URL、確認日、確認者 等）が欠けている … 不合格
    台帳表記違い  台帳に近い文献はあるが、記事の表記が台帳の表記と違う … 不合格
    要再照合     通信障害で照合できず、台帳にも無い（未検証）… 不合格

    不合格の理由は category 列で4つ（＋通信失敗）に分かれる:
      合成疑い／書誌不一致／PubMed照合不能で台帳に無い／台帳はあるが記事の表記と違う／通信失敗（未検証）

終了コード（意味は旧版と同じ。不合格の範囲が広がった）:
    0 = 全文献が OK または 台帳OK（ゲート通過）
    1 = 不合格の文献が1件以上
    2 = 実行エラー（対象なし・台帳ファイルの読込失敗など）

台帳:
    scripts/refs_ledger.csv（UTF-8 CSV・1文献1行・git で差分が読める）。同定キーは
    ident_key()（NFKC → 発音区別符号を除去 → 小文字化 → 英数字と仮名・漢字以外を全部除去 → SHA-1 先頭16桁）。
    台帳に載せるのは「確認URLを開いて照合した人」だけ。手順は
    PawMedical_HQ/参照文献監査_2026-11-16_対象外分類の再点検/verify_refs改修/02_台帳の運用手順.md
    実行のたびに「台帳で合格した文献」を一覧で出し、git の HEAD に無い（未コミットの新規・変更）行には
    ★を付ける。台帳への追記が検証を経ずに通る抜け道にならないよう、追加は必ず目に見える。

既知の不合格リスト（任意）:
    再点検で「合成疑い／書誌誤り／確認不能／未確認」と判定した文献。公開リポジトリには置かず
    PawMedical_HQ 側に置く（--known-bad で指定。既定パスに無ければ読まない）。

制約（監査時に判明した限界。ここを疑ってから人間が再確認する）:
    - JAAHA/JSAP 等の略誌名は [Journal] 検索で引けない → JOURNAL_ALIASES で正式TAへ展開する
    - 団体著者（ACVIM/AAHA等）は著者検索から漏れる
    - JAVMA/AJVR は2023年以降どの論文も頁が「1-N」＝巻＋頁1 のスロットは一意でない
      （2026-09-09: 号[IP]を含めて照合し、占有者が複数なら「★最重症」を立てない）
    - 長いタイトルの引用句検索 "…"[Title] は PubMed が 0件を返す（2026-09-09: 単語ANDへ変更）
    - 姓が複数語の著者は索引側で結合される（記事 Del Prete G → PubMed Prete GD）
    - PubMed に収載されていない号・誌（JVECC 2003〜2008年、In Practice 等）は Crossref で照合する（2026-11-16）
    - 補遺号は「巻・Suppl 番号・号」に分けて比較する（2026-11-16。読めないから一致、にはしない）
    - 誌名・題名の比較では ä/a 等の発音区別符号の差を無視する（2026-11-16）
    - 教科書の章が実在するかは自動では確かめられない → 台帳の章・頁で担保する

判定ロジックを変えたら CACHE_VERSION を +1 すること（--pmid-cache が旧判定を返さないように）。
"""

import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

# Windows cp932 コンソールで丸数字・絵文字・ウムラウトがクラッシュするため utf-8 化する。
# pythonw の子プロセスでは sys.stdout が None になる（print は黙って捨てるので、reconfigure だけ守る）。
for _s in ("stdout", "stderr"):
    try:
        _st = getattr(sys, _s)
        if _st is not None:
            _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("bs4 が必要です: pip install beautifulsoup4", file=sys.stderr)
    raise

SCRIPT_DIR = Path(__file__).resolve().parent
SITE_ROOT = SCRIPT_DIR.parent
TOPICS_DIR = SITE_ROOT / "topics"
LEDGER_PATH = SCRIPT_DIR / "refs_ledger.csv"
LEDGER_REL = "scripts/refs_ledger.csv"
KNOWN_BAD_PATH = (SITE_ROOT.parent / "PawMedical_HQ" / "参照文献監査_2026-11-16_対象外分類の再点検"
                  / "verify_refs改修" / "refs_known_bad.csv")
LEDGER_GUIDE = ("PawMedical_HQ/参照文献監査_2026-11-16_対象外分類の再点検/verify_refs改修/"
                "02_台帳の運用手順.md")

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CROSSREF = "https://api.crossref.org/works"
USER_AGENT = "VetEvidence-verify-refs/2.0 (+https://pawmedicaljp.com)"
CONTACT_EMAIL = "info@pawmedicaljp.com"

V_OK = "OK"
V_LEDGER = "台帳OK"
V_BIB = "書誌誤り"
V_SYNTH = "合成疑い"
V_MISSING = "不在"
V_NOLEDGER = "台帳なし"
V_LEDGER_BAD = "台帳不備"
V_LEDGER_DIFF = "台帳表記違い"
V_RETRY = "要再照合"   # E-utilities 障害で照合できなかった＝未検証。通信失敗を「合成疑い」に化けさせない
V_OUT = "対象外"       # 旧版の区分名（互換のため定数だけ残す。改修後は判定として返さない）
V_LEDGER_WHOLE = "台帳OK（書籍全体）"   # 章を名指ししない書籍全体の引用。合格だが警告として必ず一覧に出す
PASS_VERDICTS = (V_OK, V_LEDGER, V_LEDGER_WHOLE)
WARN_WHOLE_BOOK = "書籍全体の引用（章・頁の特定を推奨）"
FAIL_VERDICTS = (V_SYNTH, V_BIB, V_MISSING, V_NOLEDGER, V_LEDGER_BAD, V_LEDGER_DIFF, V_RETRY)
ALL_VERDICTS = PASS_VERDICTS + FAIL_VERDICTS

C_SYNTH = "合成疑い"
C_BIB = "書誌不一致"
C_NOLEDGER = "PubMed照合不能で台帳に無い"
C_DIFF = "台帳はあるが記事の表記と違う"
C_RETRY = "通信失敗（未検証）"
CATEGORY = {
    V_SYNTH: C_SYNTH, V_BIB: C_BIB, V_MISSING: C_NOLEDGER, V_NOLEDGER: C_NOLEDGER,
    V_LEDGER_BAD: C_NOLEDGER, V_LEDGER_DIFF: C_DIFF, V_RETRY: C_RETRY,
}
NEXT_ACTION = {
    V_SYNTH: "原著を特定して参照を差し替える（題名でPubMed/Crossrefを検索し、無ければその参照と根拠の記述を外す）→ 再実行",
    V_BIB: "備考の『実際』の値に記事の書誌を合わせる（原著のPubMed/DOIページで確認）→ 再実行",
    V_MISSING: "論文なら誌名・年・巻・頁を補う。PubMed非収載なら発行元URLを開いて照合し、台帳に1行追記（手順: " + LEDGER_GUIDE + "）",
    V_NOLEDGER: "確認URL（DOI・ISBN・発行元ページ）を開いて書誌（書籍は章・頁まで）を照合し、scripts/refs_ledger.csv に1行追記（手順: " + LEDGER_GUIDE + "）",
    V_LEDGER_BAD: "台帳の該当行の欠けている項目（備考に記載）を、確認URLを開いて照合してから埋める（手順: " + LEDGER_GUIDE + "）",
    V_LEDGER_DIFF: "記事の表記を台帳の表記に合わせる。記事側が正しいなら、その表記で確認し直して台帳に追記する",
    V_RETRY: "通信を確認して再実行（NCBI/Crossref に到達できなかった。未検証のまま公開しない）",
}

# 判定ロジックを変えたら必ず +1 する。--pmid-cache は版数が違えば読み捨てて空から始める。
# （2026-09-09: 版数を入れないと、ロジックを直しても旧判定がキャッシュから返って回帰が無意味になる）
# 3: 2026-11-16 改修（Suppl・発音区別符号・題名候補・Crossref 予備照合・PubMed停止語）
# 4: 2026-11-16 追加改修（英数字の論文番号 e-locator・書籍全体の引用・変更した参照だけ止めるモード）
CACHE_VERSION = 4


class EutilsError(RuntimeError):
    pass


# ---------------------------------------------------------------- 通信（テストで差し替える）

def _urlopen_get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


# テストはここを差し替えて、保存済みの応答で回す（scripts/tests/）
HTTP_GET = _urlopen_get


def http_get(url, timeout):
    return HTTP_GET(url, timeout)


# ---------------------------------------------------------------- 文字の正規化

JOURNAL_ALIASES = {
    "javma": "J Am Vet Med Assoc",
    "jvim": "J Vet Intern Med",
    "jvecc": "J Vet Emerg Crit Care",
    "jaaha": "J Am Anim Hosp Assoc",
    "jsap": "J Small Anim Pract",
    "jfms": "J Feline Med Surg",
    "jvms": "J Vet Med Sci",
    "vet emerg crit care": "J Vet Emerg Crit Care",
    "j vet emerg crit care san antonio": "J Vet Emerg Crit Care",
    "vet clin north am small anim pract": "Vet Clin North Am Small Anim Pract",
    "compend contin educ vet": "Compend Contin Educ Vet",
    "am j vet res": "Am J Vet Res",
    "n engl j med": "N Engl J Med",
}

# PubMed に載らない媒体（誌名が一致したら PubMed 照合は省き、Crossref → 台帳へ）
NON_PUBMED_JOURNALS = (
    "today's veterinary practice",
    "todays veterinary practice",
    "dvm360",
    "veterinary practice news",
    "clinician's brief",
    "clinicians brief",
    "vin",
)

# 書籍・教科書の指標（台帳の「章・頁」まで要求する）
BOOK_PATTERNS = (
    r"\b\d+(?:st|nd|rd|th)\s+ed(?:ition)?\b",
    r"\(\s*\d+(?:st|nd|rd|th)\s+ed\.?\s*\)",
    r"\beds?\.\s",
    r"\beds?\.?\s*$",
    r"\bIn:\s",
    r"\bChapter\b",
    r"\bHandbook\b",
    r"\bManual\s+of\b",
    r"\bBSAVA\s+Manual\b",
    r"\bTextbook\b",
    r"\bPlumb'?s\b",
    r"\bElsevier\b",
    # 出版社名は著者の姓（Saunders AB 等）と衝突するので、後ろにイニシャルが続くものは除く
    r"\bWiley(?:-Blackwell)?\b(?!\s+[A-Z]{1,3}\b)",
    r"(?<!-)\bBlackwell\b(?!\s+[A-Z]{1,3}\b)",
    r"\bSaunders(?:\s*/?\s*Elsevier)?\s*[;,.]\s*(?:19|20)\d{2}\b",
    r"\bSaunders\s+Elsevier\b",
    r"\bMosby\b(?!\s+[A-Z]{1,3}\b)",
    r"\bTeton\s+NewMedia\b",
    r"\bLea\s*&\s*Febiger\b",
    r"\bISBN\b",
)

# ガイドライン・団体資料・Web 資料の指標（PubMed で照合できないことが多い）
NONPUBMED_PATTERNS = (
    r"\bWSAVA\b\s+.*\bGuidelines?\b",
    r"\bAAHA\b\s+.*\bGuidelines?\b",
    r"\bAAFP\b\s+.*\bGuidelines?\b",
    r"\bPosition\s+Statement\b",
    r"\bWhite\s+Paper\b",
    r"\bAccessed\b",
    r"https?://",
)

# 「cornell.edu」のようなドメイン様トークン。https:// 付きは NONPUBMED_PATTERNS 側で拾う
DOMAINISH_RE = re.compile(r"\b[a-z0-9][a-z0-9-]*\.(?:edu|com|org|gov|net|int)\b", re.IGNORECASE)
# 団体名。年も巻も無い文献に限って「Web資料」と見なす（論文タイトル中の University 等で誤爆させない）
ORGANIZATION_RE = re.compile(
    r"\b(?:University|College|Center|Centre|Institute|Society|Association|Foundation|"
    r"Manual|Merck|IRIS|International Renal Interest Society|FDA|AVMA|AVDC|ACVIM|ENOVAT|ISFM)\b",
    re.IGNORECASE)
JP_CHAR_RE = re.compile(r"[ぁ-んァ-ヶ一-龥]")
JP_YEAR_RE = re.compile(r"\d{4}\s*年")

# PubMed の停止語（[Title] で検索すると 0件になる語）＋独自の除外語
# 2026-11-16: 「What has changed in …」の What で検索が 0件になり誤判定していた
STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "on", "for", "with", "to", "from",
    "by", "as", "at", "or", "its", "their", "study", "cases", "case", "review",
    "using", "after", "during", "into", "between", "versus", "vs",
    "about", "again", "all", "almost", "also", "although", "always", "among", "another",
    "any", "are", "be", "because", "been", "before", "being", "both", "but", "can",
    "could", "did", "do", "does", "done", "due", "each", "either", "enough", "especially",
    "etc", "found", "further", "had", "has", "have", "having", "here", "how", "however",
    "if", "is", "it", "itself", "just", "made", "mainly", "make", "may", "might", "most",
    "mostly", "must", "nearly", "neither", "no", "nor", "obtained", "often", "our",
    "overall", "perhaps", "quite", "rather", "really", "regarding", "seem", "seen",
    "several", "should", "show", "showed", "shown", "shows", "significantly", "since",
    "so", "some", "such", "than", "that", "them", "then", "there", "therefore", "these",
    "they", "this", "those", "through", "thus", "upon", "use", "used", "various", "very",
    "was", "we", "were", "what", "when", "which", "while", "within", "without", "would",
}

_FOLD = str.maketrans({"ß": "ss", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o", "ł": "l",
                       "Ł": "l", "đ": "d", "Đ": "d", "œ": "oe", "Œ": "oe", "’": "'", "‘": "'"})


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s)


def fold(s: str) -> str:
    """NFKC → 発音区別符号を除去（Tierärztl → Tierarztl）。ASCII 以外の英字の差で誤判定しないため。"""
    s = nfkc(s or "").translate(_FOLD)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return unicodedata.normalize("NFC", s)


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def norm_title(s: str) -> str:
    s = fold(s or "").lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def sim(a: str, b: str) -> float:
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


TRAIL_YEAR_RE = re.compile(r"\s*\(\s*(?:19|20)\d{2}\s*\)\s*$")


def title_candidates(title: str):
    """記事のタイトル候補。著者名がタイトル側に紛れ込んだ（van Sluijs 等）場合に備え、
    『. 』で区切った後ろ側の連結と、末尾の (2003) のような年注記を外したものも候補にする。"""
    t = squash(title)
    if not t:
        return []
    out = [t]
    segs = [s for s in re.split(r"\.\s+", t) if s]
    for k in range(1, len(segs)):
        tail = ". ".join(segs[k:])
        if len(norm_title(tail).split()) >= 3:
            out.append(tail)
    for c in list(out):
        c2 = TRAIL_YEAR_RE.sub("", c)
        if c2 != c:
            out.append(c2)
    return out


def title_score(title: str, real: str) -> float:
    return max((sim(c, real) for c in title_candidates(title)), default=0.0)


def title_contained(title: str, real: str, need=0.9) -> bool:
    """記事の題名の内容語（停止語・4文字未満を除く）が、実際の題名に need 以上の割合で含まれるか。
    書誌スロット（誌名・年・巻・始頁）が完全に一致したときだけ使う。語が4つ未満なら判定しない。"""
    rw = set(norm_title(real).split())
    best = 0.0
    for c in title_candidates(title):
        words = [w for w in norm_title(c).split() if len(w) >= 4 and w not in STOPWORDS]
        if len(words) >= 4:
            best = max(best, sum(1 for w in words if w in rw) / len(words))
    return best >= need


def norm_journal(s: str) -> str:
    s = fold(s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return JOURNAL_ALIASES.get(s, s).lower() if s in JOURNAL_ALIASES else s


def expand_journal(s: str) -> str:
    """記事側の略誌名を PubMed の TA（正式略誌名）へ展開する。"""
    key = norm_journal(s)
    return JOURNAL_ALIASES.get(key, squash(s))


def journal_equal(a: str, b: str) -> bool:
    na, nb = norm_journal(expand_journal(a)), norm_journal(expand_journal(b))
    if not na or not nb:
        return False
    if na == nb:
        return True
    return na.startswith(nb) or nb.startswith(na)


_JSTOP = {"of", "and", "the", "for", "in", "on"}


def journal_abbrev_of(abbr: str, full: str) -> bool:
    """記事の略誌名 abbr が正式誌名 full の略記になっているか（Crossref 照合のときだけ使う）。
    Crossref の短縮誌名は NLM 略記と違う（"J Vet Emergen Crit Care"）ため、正式名
    "Journal of Veterinary Emergency and Critical Care" と語ごとの前方一致で比べる。
    語数が同じで、記事側の各語が正式名の各語の先頭に一致するときだけ一致（Vet Rec ≠ Vet Res）。
    PubMed 照合では使わない（NLM 略記との差＝Topics/Top のような略記誤りは書誌誤りとして残す）。"""
    ta = [w for w in norm_journal(expand_journal(abbr)).split() if w not in _JSTOP]
    tb = [w for w in norm_journal(full).split() if w not in _JSTOP]
    if len(ta) < 2 or len(ta) != len(tb):
        return False
    return all(y.startswith(x) for x, y in zip(ta, tb))


def first_page(pages: str) -> str:
    if not pages:
        return ""
    m = re.match(r"\s*([A-Za-z]?\d+)", nfkc(pages))
    return m.group(1) if m else ""


def pages_equal(a: str, b: str) -> bool:
    """記事の頁 a と実際の頁 b の始頁が一致するか。
    PubMed が頁の代わりに e-location（"doi: 10.3390/v16071144"）を返す誌（MDPI・Frontiers 等）は、
    記事の論文番号（1144）が DOI 末尾の論文番号と一致するかで比べる（2026-11-16）。"""
    a, b = nfkc(a or ""), nfkc(b or "")
    if b.strip().lower().startswith("doi"):
        # OUP 等は論文番号が英数字（JVIM 2026 の "aalaf017"）。DOI の末尾がその番号そのものなら一致
        tok = a.strip().split("-")[0].strip().lower()
        if len(tok) >= 4 and re.fullmatch(r"[a-z]+\d+", tok) and re.search(r"[/.]" + re.escape(tok) + r"\s*$", b.lower()):
            return True
        m = re.search(r"(\d+)\s*$", b)
        art = re.match(r"\s*[eE]?(\d+)\s*$", a.split("-")[0])
        if not (m and art):
            return False
        digits, num = m.group(1), art.group(1)
        k = max(len(num), 4)
        try:
            return int(digits[-k:]) == int(num)
        except ValueError:
            return False
    fa, fb = first_page(a), first_page(b)
    return bool(fa) and fa == fb


SUPPL_RE = re.compile(r"suppl(?:ement)?\.?\s*(\d*)", re.IGNORECASE)


def vol_parts(volume: str, issue: str):
    """巻・号を (巻の数字, 号の数字, 補遺) に分ける。
    "17 Suppl 1" → ("17", "", "S1") / "36", "Suppl 1" → ("36", "", "S1") / "136", "7 Suppl" → ("136", "7", "S")"""
    v, i = nfkc(volume or ""), nfkc(issue or "")
    # Crossref は補遺号を号欄に "S2" と書く（In Practice 38(S2)）
    i = re.sub(r"^\s*S\s*(\d+)\s*$", r"Suppl \1", i)
    m = SUPPL_RE.search(f"{v} {i}")
    suppl = ("S" + (m.group(1) or "")) if m else ""
    bm = re.match(r"\s*(\d+)", v)
    base = bm.group(1) if bm else squash(v)
    icore = SUPPL_RE.sub(" ", i)
    im = re.search(r"\d+", icore)
    return base, (im.group(0) if im else ""), suppl


def suppl_equal(a: str, b: str) -> bool:
    if bool(a) != bool(b):
        return False
    if not a:
        return True
    na, nb = a[1:], b[1:]
    return not na or not nb or na == nb


# ---------------------------------------------------------------- 同定キー（台帳用）

def ident_norm(s: str) -> str:
    """台帳の同定キー用の正規化:
    NFKC → 発音区別符号を除去（ä→a, ß→ss）→ casefold → 英数字・仮名・漢字以外（空白・句読点・
    ダッシュ・引用符・括弧）を全部除去。表記ゆれ（スペース・カンマ・全角半角・ウムラウト）に耐える。"""
    s = fold(s or "").casefold()
    return re.sub(r"[^0-9a-z぀-ヿ一-鿿]", "", s)


def ident_key(s: str) -> str:
    return hashlib.sha1(ident_norm(s).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- 文献の抽出

class Ref:
    __slots__ = ("num", "raw", "authors", "title", "journal", "year",
                 "volume", "issue", "pages", "first_author", "em_journals")

    def __init__(self, num, raw):
        self.num = num
        self.raw = raw
        self.authors = ""
        self.title = ""
        self.journal = ""
        self.year = ""
        self.volume = ""
        self.issue = ""
        self.pages = ""
        self.first_author = ""
        self.em_journals = []

    def key(self) -> str:
        return hashlib.sha1(norm_title(self.raw).encode("utf-8")).hexdigest()

    def bib_str(self) -> str:
        v = self.volume + (f"({self.issue})" if self.issue else "")
        tail = ";".join(x for x in [self.year, v] if x)
        if self.pages:
            tail += f":{self.pages}"
        return squash(f"{self.journal} {tail}")


def extract_from_html(path: Path):
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    div = soup.find("div", id="refs")
    if div is None:
        return []
    ol = div.find("ol")
    if ol is None:
        return []
    refs = []
    for i, li in enumerate(ol.find_all("li"), start=1):
        r = Ref(i, squash(li.get_text(" ", strip=True)))
        r.em_journals = [squash(em.get_text(" ", strip=True)) for em in li.find_all("em")]
        refs.append(r)
    return refs


MD_REF_HEAD = re.compile(r"^##\s*.*参[照考]\s*論文")
MD_REF_ITEM = re.compile(r"^\s*(\d+)\.\s+(.*)$")


def extract_from_md(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    refs, in_refs, cur = [], False, None
    for line in lines:
        if line.startswith("## "):
            if MD_REF_HEAD.match(line):
                in_refs = True
                continue
            if in_refs:
                break
            continue
        if not in_refs:
            continue
        if line.strip().startswith("---"):
            break
        m = MD_REF_ITEM.match(line)
        if m:
            cur = Ref(int(m.group(1)), squash(m.group(2)))
            refs.append(cur)
        elif cur is not None and line.strip():
            cur.raw = squash(cur.raw + " " + line.strip())
    return refs


def extract(path: Path):
    if path.suffix.lower() in (".html", ".htm"):
        return extract_from_html(path)
    return extract_from_md(path)


# ---------------------------------------------------------------- 書誌のパース

YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_PARTICLE = r"(?:van|von|de|der|den|del|della|di|da|du|dos|das|le|la|ter|ten|st)"
_NAME = r"[A-Z][A-Za-z'’\-]+"
# 「Stafford Johnson M」「van Sluijs FJ」「van den Brom WE」のような複合姓も拾う
AUTHOR_HEAD_RE = re.compile(
    rf"^(?:{_PARTICLE}\s+)*(?:{_NAME}\s+)+[A-Z]{{1,3}}\b(?=\s*[,;]|\s*$)")
FIRST_AUTHOR_RE = re.compile(
    rf"^((?:{_PARTICLE}\s+)*(?:{_NAME}\s+)*?{_NAME})\s+([A-Z]{{1,3}})\b(?=\s*[,;]|\s*$|\s+et\b)")
JOURNALish_RE = re.compile(
    r"^(?:J\b|JAVMA|JVIM|JVECC|JAAHA|JSAP|JFMS|JVMS|Vet\b|Am J\b|Aust\b|Can\b|Ir\b|"
    r"BMC\b|Front\b|PLoS\b|N Engl\b|Top\b|Clin\b|Compend\b|Anim\b|Res Vet\b|Small Anim\b|"
    r"Acta\b|Sci Rep\b|Animals\b|Pathogens\b|Microorganisms\b|Viruses\b|Vaccines\b|In Practice\b)",
    re.IGNORECASE,
)


def pick_year(text: str):
    """『年;巻』の年を優先して選ぶ（本文中の (1987-1993) 等に釣られないため）。"""
    cands = list(YEAR_RE.finditer(text))
    if not cands:
        return None
    for m in cands:
        rest = text[m.end():m.end() + 3]
        if rest.lstrip().startswith(";"):
            return m
    return cands[-1]


def looks_like_journal(seg: str) -> bool:
    seg = squash(seg).strip(" ,.;:")
    if not seg or len(seg.split()) > 9:
        return False
    if JOURNALish_RE.match(seg):
        return True
    if norm_journal(seg) in JOURNAL_ALIASES:
        return True
    words = [w for w in seg.split() if w]
    caps = sum(1 for w in words if w[:1].isupper())
    return len(words) <= 6 and caps >= max(1, len(words) - 1)


# 『年;巻 Suppl N(号):頁』。2026-11-16: 「17 Suppl 1:S296」「38(suppl 2):17-21」を巻・号・頁に分けて読む
VOL_TAIL_RE = re.compile(
    r"\s*;\s*(\d+)\s*(Suppl(?:ement)?\.?\s*\d*)?\s*(?:\(\s*([^)]*?)\s*\))?\s*(?::\s*([^\s;.]+))?",
    re.IGNORECASE)


def parse_ref(r: Ref) -> Ref:
    t = squash(nfkc(r.raw))
    ym = pick_year(t)

    if ym:
        r.year = ym.group(0)
        head = t[:ym.start()].strip(" ,.;:")
        tail = t[ym.end():]
        m = VOL_TAIL_RE.match(tail)
        if m:
            r.volume = m.group(1) or ""
            sup = squash(m.group(2) or "")
            iss = (m.group(3) or "").strip()
            r.issue = squash(f"{iss} {sup}") if sup else iss
            r.pages = (m.group(4) or "").strip().rstrip(".")
        else:
            m2 = re.search(r"\b(\d+)\s*\(\s*([^)]*?)\s*\)\s*:\s*([^\s;.]+)", tail)
            if m2:
                r.volume, r.issue, r.pages = m2.group(1), m2.group(2), m2.group(3).rstrip(".")
    else:
        head = t.strip(" ,.;:")

    # 誌名は <em> があればそれを優先（年の直前に来る <em> を採る）
    em_j = ""
    for em in r.em_journals:
        if em and looks_like_journal(em):
            em_j = em
    segs = [s.strip(" ,.;:") for s in re.split(r"\.\s+", head) if s.strip(" ,.;:")]

    if em_j:
        r.journal = em_j
        idx = head.rfind(em_j)
        before = head[:idx].strip(" ,.;:") if idx > 0 else head
        segs = [s.strip(" ,.;:") for s in re.split(r"\.\s+", before) if s.strip(" ,.;:")]
    elif segs and looks_like_journal(segs[-1]):
        r.journal = segs[-1]
        segs = segs[:-1]

    if segs:
        if AUTHOR_HEAD_RE.match(segs[0]) or "et al" in segs[0].lower():
            r.authors = segs[0]
            r.title = ". ".join(segs[1:])
        else:
            r.title = ". ".join(segs)
    if not r.title and r.authors:
        r.title, r.authors = r.authors, ""

    r.title = r.title.strip(" ,.;:")
    am = FIRST_AUTHOR_RE.match(r.authors)
    if am:
        r.first_author = f"{am.group(1)} {am.group(2)}"
    return r


# 「ed.」「eds.」は小文字だけ（著者のイニシャル「Laughrun ED.」を編者と取り違えないため）
_CASE_SENSITIVE_BOOK = {r"\bIn:\s", r"\beds?\.\s", r"\beds?\.?\s*$"} | {p for p in BOOK_PATTERNS if "[A-Z]" in p}


def book_reason(r: Ref) -> str:
    for pat in BOOK_PATTERNS:
        m = re.search(pat, r.raw, 0 if pat in _CASE_SENSITIVE_BOOK else re.IGNORECASE)
        if m:
            return f"書籍の指標: 「{squash(m.group(0))}」"
    return ""


def nonpubmed_reason(r: Ref) -> str:
    """PubMed で照合できない可能性が高い（ガイドライン・Web・団体資料・和書・非収載誌）なら理由を返す。"""
    for pat in NONPUBMED_PATTERNS:
        m = re.search(pat, r.raw, re.IGNORECASE)
        if m:
            return f"ガイドライン/Web資料の指標: 「{squash(m.group(0))}」"
    jn = norm_journal(r.journal)
    for bad in NON_PUBMED_JOURNALS:
        if jn and (jn == norm_journal(bad) or norm_journal(bad) in jn):
            return f"PubMed非収載誌: {r.journal}"
    m = DOMAINISH_RE.search(r.raw)
    if m:
        return f"Web資料: 「{squash(m.group(0))}」"
    if not r.year and not r.volume:
        m = ORGANIZATION_RE.search(r.raw)
        if m:
            return f"Web資料/団体資料: 「{squash(m.group(0))}」"
    if JP_YEAR_RE.search(r.raw) or (JP_CHAR_RE.search(r.title or "") and not r.journal):
        return "和書/国内資料"
    return ""


def classify(r: Ref):
    """('book' | 'nonpubmed' | 'article', 理由)。book は台帳の章・頁まで要求する。"""
    br = book_reason(r)
    nr = nonpubmed_reason(r)
    # オンラインの資料（URL・ドメイン付き）は、章立ての指標（In: / 版）が無ければ Web 資料として扱う
    if br and nr.startswith(("Web資料", "ガイドライン/Web資料の指標: 「http")) \
            and not re.search(r"\bIn:\s|\b\d+(?:st|nd|rd|th)\s+ed", r.raw):
        return "nonpubmed", nr
    if br:
        return "book", br
    if nr:
        return "nonpubmed", nr
    return "article", ""


_EDITION_RE = r"\b\d+(?:st|nd|rd|th)\s+ed(?:ition)?\b\.?"
_PUBLISHER_WORDS = (r"Elsevier|Saunders|Wiley|Blackwell|BSAVA|Mosby|Lea\s*&\s*Febiger|Teton\s+NewMedia|"
                    r"Springer|CRC\s+Press|Butterworth[- ]Heinemann|Churchill\s+Livingstone|Lippincott|"
                    r"Williams\s*&\s*Wilkins|Inc|Ltd|Press|Publishing|Publishers|Company|Co")
_CITY_WORDS = r"St\.?\s*Louis|Philadelphia|Ames|Oxford|Gloucester|Hoboken|Chichester|Quedgeley|Jackson|MO|PA|IA|NJ|UK|USA"
_TAIL_START_RE = re.compile(
    rf"(?:^|[\s,.;:]){_EDITION_RE}|[,.;:]\s*(?:{_PUBLISHER_WORDS}|{_CITY_WORDS})\b|[,.;]\s*(?:19|20)\d{{2}}\b",
    re.IGNORECASE)
_TAIL_TOKEN_RE = re.compile(
    rf"{_EDITION_RE}|\b(?:{_PUBLISHER_WORDS}|{_CITY_WORDS})\b|\b(?:19|20)\d{{2}}\b|[\s,.;:/&()\-]+",
    re.IGNORECASE)


def whole_book_title(r: Ref) -> str:
    """書籍全体の引用（章を名指ししていない）なら書名を返す。章らしきもの・曖昧なものは空文字（＝章ありとして厳しく扱う）。

    条件（すべて満たすときだけ「書籍全体」）:
      - book に分類され、「In:」「Chapter」「pp」「年:頁」が無い
      - 先頭の著者/編者の段落を除くと、書名は1段落だけ（『. 』を含まない＝章題＋書名の並びではない）
      - 書名の後ろが「版・出版社・都市・年・句読点」だけ（括弧書きの注記や章番号などが残れば不可）
    """
    if classify(r)[0] != "book":
        return ""
    t = squash(nfkc(r.raw))
    if re.search(r"\bIn:\s|\bChapters?\b|\bCh\.\s*\d|\bpp\.?\s*\d|\bSection\b|(?:19|20)\d{2}\s*:\s*\d", t, re.IGNORECASE):
        return ""
    segs = [s for s in re.split(r"\.\s+", t) if s.strip(" ,.;:")]
    if not segs:
        return ""
    first = segs[0].strip(" ,.;:")
    body = t
    if AUTHOR_HEAD_RE.match(first) or re.search(r"\bet al\b|\beds?$", first):
        body = t[len(segs[0]):].lstrip(" .")
    m = _TAIL_START_RE.search(body)
    if not m:
        return ""
    title = body[:m.start()].strip(" ,.;:")
    tail = body[m.start():]
    if not title or len(title.split()) < 2 or re.search(r"\.\s", title):
        return ""
    if _TAIL_TOKEN_RE.sub("", tail).strip():
        return ""
    return title


def is_out_of_scope(r: Ref) -> str:
    """旧版互換: 旧版で「対象外」に分類された種類なら理由を返す（改修後は合格を意味しない）。"""
    kind, reason = classify(r)
    return reason if kind != "article" else ""


def has_slot(r: Ref) -> bool:
    return bool(r.journal and r.year and r.volume and first_page(r.pages))


# ---------------------------------------------------------------- PubMed / Crossref

class Pubmed:
    def __init__(self, sleep=0.4, api_key=None, timeout=30, retry_sleep=2.0):
        self.sleep = sleep
        self.api_key = api_key
        self.timeout = timeout
        self.retry_sleep = retry_sleep
        self._last = 0.0
        self.calls = 0

    def _get(self, endpoint, params):
        p = dict(params)
        p.setdefault("tool", "vetevidence-verify-refs")
        p.setdefault("email", CONTACT_EMAIL)
        if self.api_key:
            p["api_key"] = self.api_key
        url = EUTILS + endpoint + "?" + urllib.parse.urlencode(p)
        wait = self.sleep - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        last_err = None
        for attempt in range(4):
            try:
                body = http_get(url, self.timeout)
                self._last = time.time()
                self.calls += 1
                return body
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(self.retry_sleep * (attempt + 1))
        self._last = time.time()
        raise EutilsError(f"E-utilities 失敗: {last_err}")

    def esearch(self, term, retmax=10):
        body = self._get("esearch.fcgi", {
            "db": "pubmed", "term": term, "retmode": "json", "retmax": retmax,
        })
        try:
            data = json.loads(body)
        except Exception as e:  # noqa: BLE001
            raise EutilsError(f"esearch のJSONを解釈できません: {e}") from e
        return data.get("esearchresult", {}).get("idlist", []) or []

    def esummary(self, pmids):
        if not pmids:
            return []
        data = {}
        for attempt in range(2):
            body = self._get("esummary.fcgi", {
                "db": "pubmed", "id": ",".join(pmids), "retmode": "json",
            })
            try:
                data = json.loads(body).get("result", {})
            except Exception as e:  # noqa: BLE001
                raise EutilsError(f"esummary のJSONを解釈できません: {e}") from e
            if data.get("uids"):
                break
            # 2026-11-16: 実在PMIDに対し uids:[] が一過性に返ることがある。空を「候補なし」と扱うと
            # 判定が化ける（旧版は max() で落ちた）ので、1回取り直し、なお空なら通信障害扱いにする
            time.sleep(self.retry_sleep)
        else:
            raise EutilsError(f"esummary が空を返しました（PMID {','.join(pmids[:5])}）")
        out = []
        for pid in data.get("uids", []):
            d = data.get(pid, {})
            authors = [a.get("name", "") for a in d.get("authors", []) if a.get("authtype") == "Author"]
            ym = re.search(r"(?:19|20)\d{2}", f"{d.get('pubdate','')} {d.get('sortpubdate','')}")
            out.append({
                "pmid": pid,
                "title": squash(re.sub(r"<[^>]+>", "", d.get("title", ""))).rstrip("."),
                "journal": squash(d.get("source", "")),
                "fulljournal": squash(d.get("fulljournalname", "")),
                "volume": squash(d.get("volume", "")),
                "issue": squash(d.get("issue", "")),
                "pages": squash(d.get("pages", "")) or squash(d.get("elocationid", "")),
                "year": ym.group(0) if ym else "",
                "authors": authors,
                "first_author": authors[0] if authors else "",
            })
        return out


class Crossref:
    """PubMed 非収載の号・誌（JVECC 2003〜2008・In Practice・JSAP 旧巻等）の予備照合。
    通信に失敗したら None を返し、PubMed 側の判定をそのまま残す（落ちても合格側には倒さない）。"""

    def __init__(self, sleep=0.3, timeout=30, retry_sleep=2.0):
        self.sleep = sleep
        self.timeout = timeout
        self.retry_sleep = retry_sleep
        self._last = 0.0
        self.calls = 0

    def search(self, text, rows=5):
        params = {
            "query.bibliographic": squash(re.sub(r"https?://\S+", " ", nfkc(text)))[:400],
            "rows": rows,
            "select": "DOI,title,container-title,short-container-title,volume,issue,page,"
                      "issued,published-print,published-online,author,type",
            "mailto": CONTACT_EMAIL,
        }
        url = CROSSREF + "?" + urllib.parse.urlencode(params)
        wait = self.sleep - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        body = None
        for attempt in range(3):
            try:
                body = http_get(url, self.timeout)
                self.calls += 1
                break
            except Exception:  # noqa: BLE001
                time.sleep(self.retry_sleep * (attempt + 1))
        self._last = time.time()
        if body is None:
            return None
        try:
            items = json.loads(body).get("message", {}).get("items", []) or []
        except Exception:  # noqa: BLE001
            return None
        out = []
        for it in items:
            def _y(k):
                dp = (it.get(k) or {}).get("date-parts") or [[None]]
                return str(dp[0][0]) if dp and dp[0] and dp[0][0] else ""
            years = [y for y in (_y("published-print"), _y("issued"), _y("published-online")) if y]
            authors = []
            for a in it.get("author", []) or []:
                fam = a.get("family", "")
                ini = "".join(p[0] for p in re.split(r"[\s\-\.]+", a.get("given", "")) if p)
                if fam:
                    authors.append(squash(f"{fam} {ini}"))
            ct = (it.get("container-title") or [""])
            sct = (it.get("short-container-title") or [""])
            out.append({
                "doi": it.get("DOI", ""),
                "pmid": "",
                "title": squash((it.get("title") or [""])[0]),
                "journal": squash(sct[0] if sct and sct[0] else (ct[0] if ct else "")),
                "fulljournal": squash(ct[0] if ct else ""),
                "volume": squash(it.get("volume", "")),
                "issue": squash(it.get("issue", "")),
                "pages": squash(it.get("page", "")),
                "year": years[0] if years else "",
                "years": years,
                "authors": authors,
                "first_author": authors[0] if authors else "",
                "type": it.get("type", ""),
            })
        return out


def q(s: str) -> str:
    """PubMed のクエリ用にクォート内で問題になる文字を落とす。"""
    s = nfkc(s or "")
    s = re.sub(r'["\[\]()]', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def title_keywords(title, n=4):
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", fold(title or ""))
             if w.lower() not in STOPWORDS]
    seen, out = set(), []
    for w in words:
        lw = w.lower()
        if lw not in seen:
            seen.add(lw)
            out.append(w)
        if len(out) >= n:
            break
    return out


def author_variants(first_author):
    """PubMed の著者索引ゆれに対応した検索候補を返す。

    姓が複数語の著者は索引側で結合される。PubMed は姓の前半を名のイニシャルの「後ろ」に付ける:
      記事『Del Prete G』→ PubMed『Prete GD』／記事『Scott Weese J』→ PubMed『Weese JS』
    "Del Prete G" -> ["Del Prete G", "Prete GD", "Prete DG", "Prete G"]
    """
    if not first_author:
        return []
    m = FIRST_AUTHOR_RE.match(first_author)
    if not m:
        return [first_author]
    surname, ini = m.group(1), m.group(2)
    toks = surname.split()
    v = [f"{surname} {ini}"]
    if len(toks) >= 2:
        pre = "".join(t[0].upper() for t in toks[:-1])
        v.append(f"{toks[-1]} {ini}{pre}")
        v.append(f"{toks[-1]} {pre}{ini}")
        v.append(f"{toks[-1]} {ini}")
    seen, out = set(), []
    for a in v:
        if a not in seen:
            seen.add(a)
            out.append(a)
    return out


def compare_bib(r: Ref, s: dict):
    """記事側 vs 実際（PubMed / Crossref）の書誌差分リストを返す。"""
    diffs = []
    if r.journal and s.get("journal") and not journal_equal(r.journal, s["journal"]) \
            and not journal_equal(r.journal, s.get("fulljournal", "")) \
            and not (s.get("doi") and journal_abbrev_of(r.journal, s.get("fulljournal", ""))):
        diffs.append(f"誌名: 記事『{r.journal}』 / 実際『{s['journal']}』")
    a_base, a_iss, a_sup = vol_parts(r.volume, r.issue)
    s_base, s_iss, s_sup = vol_parts(s.get("volume", ""), s.get("issue", ""))
    vol_same = bool(r.volume) and a_base == s_base
    pg_same = bool(r.pages) and bool(s.get("pages")) and pages_equal(r.pages, s["pages"])
    s_years = s.get("years") or ([s["year"]] if s.get("year") else [])
    if r.year and s_years and r.year not in s_years:
        # Epub先行と冊子年で1年ズレることがある（巻・頁が一致しているなら同一論文）
        try:
            year_gap = min(abs(int(r.year) - int(y)) for y in s_years)
        except ValueError:
            year_gap = 99
        if not (year_gap == 1 and vol_same and pg_same):
            diffs.append(f"年: 記事{r.year} / 実際{s_years[0]}")
    if r.volume and s.get("volume"):
        if a_base != s_base:
            diffs.append(f"巻: 記事{r.volume} / 実際{s['volume']}")
        elif not suppl_equal(a_sup, s_sup):
            diffs.append(f"補遺号: 記事『{squash(r.volume + ' ' + r.issue)}』 / "
                         f"実際『{squash(s.get('volume', '') + ' ' + s.get('issue', ''))}』")
        elif a_iss and s_iss and a_iss != s_iss:
            diffs.append(f"号: 記事{a_iss} / 実際{s_iss}")
    if r.pages and s.get("pages") and not pages_equal(r.pages, s["pages"]):
        diffs.append(f"頁: 記事{r.pages} / 実際{s['pages']}")
    if r.first_author and s.get("first_author"):
        # PubMed は "Scott Weese J" / "Prete GD" のように姓の分割・結合が記事側と異なる。
        # 姓トークンの「いずれか」（3文字以上）が全著者名のどこかに現れれば一致とみなす。
        parts = norm_title(r.first_author).split()
        surnames = [w for w in parts[:-1] if len(w) >= 3] or [w for w in parts if len(w) >= 3]
        pool = " ".join(norm_title(a) for a in (s.get("authors") or [s["first_author"]])).split()
        if surnames and not any(w in pool for w in surnames):
            diffs.append(f"第一著者: 記事『{r.first_author}』 / 実際『{s['first_author']}』")
    return diffs


def fmt_hit(s: dict) -> str:
    v = s.get("volume", "")
    if s.get("issue"):
        v += f"({s['issue']})"
    head = f"PMID {s['pmid']}" if s.get("pmid") else f"Crossref DOI {s.get('doi', '')}"
    return (f"{head} | {s['title']} | "
            f"{s.get('journal','')} {s.get('year','')};{v}:{s.get('pages','')}")


def _res(verdict, best=None, note="", diffs=None, source="PubMed", slot_conflict=False):
    return {"verdict": verdict, "pmid": (best or {}).get("pmid", ""),
            "doi": (best or {}).get("doi", ""),
            "evidence": fmt_hit(best) if best else "", "note": note,
            "diffs": diffs or [], "source": source, "slot_conflict": slot_conflict}


def verify_pubmed(r: Ref, pm: Pubmed):
    """PubMed で1件を照合して判定 dict を返す（台帳は見ない）。"""
    slot = has_slot(r)
    if not r.title or (len(norm_title(r.title)) < 12 and not slot):
        # 著者・誌名・巻号頁が無く、特定文献を指していない説明文の類
        kws = title_keywords(r.raw, 4)
        ids = pm.esearch(" AND ".join(f"{k}[Title]" for k in kws)) if len(kws) >= 2 else []
        if not ids:
            return _res(V_MISSING, note="タイトル・著者・書誌が抽出できず、検索でも候補ゼロ。文献として成立していない")
        cands = pm.esummary(ids[:5])
        best = max(cands, key=lambda s: sim(r.raw, s["title"])) if cands else None
        if best and title_score(r.raw, best["title"]) >= 0.90 and not compare_bib(r, best):
            return _res(V_OK, best, "タイトル一致・書誌一致（書誌が短い）")
        return _res(V_SYNTH, best, "書誌が不完全（要約表現/説明文の可能性）。近似候補のみ")

    candidates = []
    slot_conflict = None  # 巻号頁のスロットを占有する「別タイトルの実在論文」

    # ① 書誌スロット照合 ── 巻号頁が一致するのにタイトルが別物＝合成捏造の最重症
    #    JAVMA/AJVR は2023年以降どの論文も頁が「1-N」なので、号を含めて段階的に絞り、
    #    スロットが一意に決まるときだけ「★最重症」を立てる（2026-09-09 修正）。
    fp = first_page(r.pages)
    if slot:
        ta = expand_journal(r.journal)
        base, iss, _sup = vol_parts(r.volume, r.issue)
        terms = []
        if iss:
            terms.append(f'"{q(ta)}"[Journal] AND {r.year}[DP] AND {base}[VI] '
                         f'AND {iss}[IP] AND {fp}[PG]')
        terms.append(f'"{q(ta)}"[Journal] AND {r.year}[DP] AND {base}[VI] AND {fp}[PG]')
        # 略誌名が [Journal] で引けない場合の保険（誌名条件を外して巻・頁で絞る）
        terms.append(f"{r.year}[DP] AND {base}[VI] AND {fp}[PG]")
        slot_ids = []
        for t in terms:
            slot_ids = pm.esearch(t, retmax=30)
            if slot_ids:
                break
        if slot_ids:
            occupants = [s for s in pm.esummary(slot_ids)
                         if journal_equal(r.journal, s.get("journal", ""))
                         or journal_equal(r.journal, s.get("fulljournal", ""))]
            if occupants:
                candidates.extend(occupants)
                best = max(occupants, key=lambda s: title_score(r.title, s["title"]))
                score = title_score(r.title, best["title"])
                if score < 0.85 and title_contained(r.title, best["title"]) and not compare_bib(r, best):
                    # 誌名・年・巻・始頁がすべて一致し、記事の題名の語が実際の題名にすべて含まれる
                    # （WSAVA 疼痛ガイドラインのように実際の題名に委員名簿まで入っている）＝同じ論文の略題
                    return _res(V_OK, best, "書誌スロット一致（記事の題名は実際の題名の略記）")
                if score >= 0.85:
                    diffs = compare_bib(r, best)
                    if not diffs:
                        return _res(V_OK, best, "書誌スロット一致")
                    return _res(V_BIB, best, " / ".join(diffs), diffs)
                pages_exact = bool(r.pages) and bool(best.get("pages")) and \
                    squash(nfkc(r.pages)).lower() == squash(nfkc(best["pages"])).lower()
                if len(occupants) == 1 or pages_exact:
                    slot_conflict = (best, score)

    # ② タイトル一致検索（STOPWORDS を抜いた単語の AND 検索。2026-09-09 修正）
    tw = title_keywords(r.title, n=12)
    ids = pm.esearch(" AND ".join(f"{w}[Title]" for w in tw), retmax=10) if len(tw) >= 3 else []
    if not ids and len(tw) > 6:
        ids = pm.esearch(" AND ".join(f"{w}[Title]" for w in tw[:6]), retmax=10)
    if ids:
        hits = pm.esummary(ids)
        candidates.extend(hits)
        best = max(hits, key=lambda s: title_score(r.title, s["title"])) if hits else None
        if best and title_score(r.title, best["title"]) >= 0.90:
            diffs = compare_bib(r, best)
            if not diffs:
                return _res(V_OK, best, "タイトル一致・書誌一致")
            if slot_conflict:
                diffs.append(f"※ 記事の巻号頁には別論文（PMID {slot_conflict[0]['pmid']}）が載っている")
            return _res(V_BIB, best, " / ".join(diffs), diffs)

    if slot_conflict:
        best, score = slot_conflict
        return _res(V_SYNTH, best,
                    ("★最重症: 記事の誌名・巻・頁は実在論文と一致するが"
                     f"タイトルが別物（タイトル一致度 {score:.2f}）。"
                     "実在論文の書誌に架空タイトルが乗っている疑い"), slot_conflict=True)

    # ③ 第一著者 + 年 + タイトル主要語
    kws = title_keywords(r.title, 3)
    ids3 = []
    if r.first_author and len(kws) >= 2:
        variants = [a.replace(".", "") for a in author_variants(r.first_author)]
        for au in variants:
            term = f'"{q(au)}"[Author]'
            if r.year:
                term += f" AND {r.year}[DP]"
            term += " AND (" + " OR ".join(f"{k}[Title]" for k in kws) + ")"
            ids3 = pm.esearch(term, retmax=10)
            if ids3:
                break
        if not ids3 and r.year:
            for au in variants:
                ids3 = pm.esearch(f'"{q(au)}"[Author] AND (' +
                                  " AND ".join(f"{k}[Title]" for k in kws[:2]) + ")", retmax=10)
                if ids3:
                    break
        hits = pm.esummary(ids3) if ids3 else []
        if hits:
            candidates.extend(hits)
            best = max(hits, key=lambda s: title_score(r.title, s["title"]))
            score = title_score(r.title, best["title"])
            if score >= 0.88:
                diffs = compare_bib(r, best)
                if score >= 0.90 and not diffs:
                    return _res(V_OK, best, "著者検索で一致・書誌一致")
                if score < 0.90:
                    diffs = diffs + [f"題名: 記事『{r.title}』 / 実際『{best['title']}』（一致度 {score:.2f}）"]
                return _res(V_BIB, best, " / ".join(diffs), diffs)

    # 年も巻も無い文献は④に進まない（照合の土台が無いものは『不在』）
    if not r.year and not r.volume:
        return _res(V_MISSING, note="書誌が無く照合不能。論文なら誌名・年・巻・頁を補う／"
                                    "PubMed非収載の資料なら発行元URLで確認して台帳に載せる")

    # ④ タイトル主要語のみで広域検索
    kws4 = title_keywords(r.title, 4)
    if len(kws4) >= 2:
        ids4 = pm.esearch(" AND ".join(f"{k}[Title]" for k in kws4), retmax=10)
        if not ids4 and r.journal and r.year:
            ids4 = pm.esearch(" AND ".join(f"{k}[Title]" for k in kws4[:2]), retmax=10)
        if ids4:
            candidates.extend(pm.esummary(ids4[:5]))

    if candidates:
        best = max(candidates, key=lambda s: title_score(r.title, s["title"]))
        score = title_score(r.title, best["title"])
        if score >= 0.90:
            diffs = compare_bib(r, best)
            if not diffs:
                return _res(V_OK, best, "広域検索で一致")
            return _res(V_BIB, best, " / ".join(diffs), diffs)
        return _res(V_SYNTH, best, f"記事タイトルに一致する論文なし（最大一致 {score:.2f}）。"
                                   "複数の実在論文の要素が混ざった合成の疑い")

    return _res(V_MISSING, note="タイトル検索・著者検索・広域検索のいずれも候補ゼロ")


def verify_crossref(r: Ref, cr: Crossref):
    """Crossref で題名・誌名・巻・頁が一致すれば OK / 題名一致で書誌差なら 書誌誤り / それ以外は None。"""
    if cr is None or not r.title:
        return None
    items = cr.search(r.raw)
    if not items:
        return None
    best = max(items, key=lambda s: title_score(r.title, s["title"]))
    score = title_score(r.title, best["title"])
    if score < 0.90:
        return None
    diffs = compare_bib(r, best)
    # 誌名が記事に書かれていて、Crossref 側の誌名と合わない場合は別物（書籍の章などに当たった）
    if r.journal and best.get("journal") and any(d.startswith("誌名") for d in diffs) and score < 0.97:
        return None
    if not diffs:
        return _res(V_OK, best, f"Crossref で一致（PubMed 非収載の号・誌）: https://doi.org/{best['doi']}",
                    source="Crossref")
    return _res(V_BIB, best, " / ".join(diffs) + f"（Crossref: https://doi.org/{best['doi']}）",
                diffs, source="Crossref")


def verify_ref(r: Ref, pm: Pubmed, cr: Crossref = None):
    """PubMed（＋Crossref 予備）で照合した判定を返す。台帳は見ない（judge_ref が見る）。
    書籍は照合しない（PubMed/Crossref では章の実在を確かめられないので、台帳に委ねる）。"""
    kind, reason = classify(r)
    if kind == "book":
        return _res(V_NOLEDGER, note=f"{reason}（書籍は章・頁まで台帳で確認する）", source="")
    if kind == "nonpubmed" and not (r.journal and r.year):
        return _res(V_NOLEDGER, note=f"{reason}（PubMed で照合できる書誌が無い）", source="")
    if kind == "nonpubmed" and nonpubmed_reason(r).startswith("PubMed非収載誌"):
        res = _res(V_MISSING, note=f"{reason}", source="")
    else:
        res = verify_pubmed(r, pm)
    if res["verdict"] in (V_SYNTH, V_MISSING) and not res.get("slot_conflict") and r.journal and r.year:
        cres = verify_crossref(r, cr)
        if cres is not None:
            return cres
        if res["verdict"] == V_SYNTH:
            res["note"] += "（Crossref でも一致なし）"
    if kind == "nonpubmed" and res["verdict"] in (V_SYNTH, V_MISSING) and not res.get("slot_conflict") \
            and not has_slot(r):
        # ガイドライン・Web 資料で巻号頁が無いもの: PubMed に無いこと自体は捏造の証拠にならない
        res = _res(V_NOLEDGER, note=f"{reason}（PubMed/Crossref で一致なし）", source="")
    return res


# ---------------------------------------------------------------- 確認済み台帳

LEDGER_FIELDS = ["ID", "同定キー", "記事の表記", "種別", "正式名称", "発行団体・出版社", "年", "版",
                 "章", "頁", "確認URL", "確認した書誌", "確認日", "確認者", "備考"]
LEDGER_KINDS = ("論文", "ガイドライン", "書籍", "Web", "団体資料", "和書")
KNOWN_BAD_FIELDS = ["同定キー", "記事の表記", "判定", "詳細", "確認URL", "確認日"]


class Ledger:
    def __init__(self, rows=None, baseline=None, path=None):
        self.path = path
        self.rows = rows or []
        self.by_key = {}
        self.warnings = []
        # baseline: git HEAD 時点の行（指紋の集合）。None は「比較できない」
        self.baseline = baseline
        for row in self.rows:
            k = row.get("同定キー", "")
            calc = ident_key(row.get("記事の表記", ""))
            if k != calc:
                self.warnings.append(f"台帳 ID {row.get('ID')}: 同定キー {k} が表記から計算した {calc} と違うため無効")
                row["_invalid"] = "同定キーが表記と一致しない"
            self.by_key.setdefault(calc, row)
        self._norms = [(ident_norm(r.get("記事の表記", "")), r) for r in self.rows]

    @staticmethod
    def fingerprint(row):
        return hashlib.sha1("\x1f".join(row.get(f, "") for f in LEDGER_FIELDS).encode("utf-8")).hexdigest()

    def is_new(self, row):
        if self.baseline is None:
            return None
        return self.fingerprint(row) not in self.baseline

    def problems(self, row, need_chapter, whole_book=False):
        """台帳行の不備を返す（空なら合格に使える）。
        whole_book=True（記事が章を名指ししない書籍全体の引用）のときは、章・頁の代わりに
        書名・出版社・年（記事に版があれば版も）の確認記録を要求する。"""
        p = []
        if row.get("_invalid"):
            p.append(row["_invalid"])
        if row.get("種別", "") not in LEDGER_KINDS:
            p.append(f"種別が不正（{row.get('種別', '')}）")
        urls = row.get("確認URL", "").split()
        if not urls or not all(u.startswith(("http://", "https://")) for u in urls):
            p.append("確認URLが無い/不正")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.get("確認日", "").strip()):
            p.append("確認日が無い/不正（YYYY-MM-DD）")
        if not row.get("確認者", "").strip():
            p.append("確認者が無い")
        if not row.get("確認した書誌", "").strip():
            p.append("確認した書誌が無い")
        if whole_book:
            for f in ("正式名称", "発行団体・出版社", "年"):
                if not row.get(f, "").strip():
                    p.append(f"書籍全体の引用だが台帳に{f}が無い")
            if re.search(_EDITION_RE, row.get("記事の表記", ""), re.IGNORECASE) and not row.get("版", "").strip():
                p.append("書籍全体の引用だが台帳に版が無い")
        elif need_chapter or row.get("種別") == "書籍":
            if not row.get("章", "").strip():
                p.append("書籍の章が無い（書名が実在しても章までは確認されていない）")
            if not row.get("頁", "").strip():
                p.append("書籍の頁が無い")
        return p

    def exact(self, raw):
        return self.by_key.get(ident_key(raw))

    def near(self, raw, threshold=0.85):
        n = ident_norm(raw)
        best, score = None, 0.0
        for rn, row in self._norms:
            if not rn:
                continue
            sm = SequenceMatcher(None, n, rn)
            if sm.real_quick_ratio() < threshold or sm.quick_ratio() < threshold:
                continue
            s = sm.ratio()
            if s > score:
                best, score = row, s
        return (best, score) if best is not None and score >= threshold else (None, 0.0)


def _read_csv_rows(text):
    return [dict(r) for r in csv.DictReader(text.splitlines())]


def load_ledger(path: Path, use_git=True):
    rows = []
    if path and path.exists():
        rows = _read_csv_rows(path.read_text(encoding="utf-8-sig"))
        missing = [f for f in LEDGER_FIELDS if rows and f not in rows[0]]
        if missing:
            raise ValueError(f"台帳の列が足りません: {missing}")
    baseline = None
    if use_git and path:
        baseline = git_baseline(path)
    return Ledger(rows, baseline, path)


def git_baseline(path: Path):
    """git HEAD 時点の台帳行の指紋集合。git が使えなければ None。HEAD に無ければ空集合。"""
    try:
        relp = path.resolve().relative_to(SITE_ROOT).as_posix()
    except Exception:
        return None
    try:
        cp = subprocess.run(["git", "-C", str(SITE_ROOT), "show", f"HEAD:{relp}"],
                            capture_output=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return None
    if cp.returncode != 0:
        err = cp.stderr.decode("utf-8", "replace")
        if "exists on disk, but not in" in err or "does not exist in" in err:
            return set()
        return None
    rows = _read_csv_rows(cp.stdout.decode("utf-8-sig", "replace"))
    return {Ledger.fingerprint(r) for r in rows}


def load_known_bad(path: Path):
    if not path or not path.exists():
        return {}
    out = {}
    for row in _read_csv_rows(path.read_text(encoding="utf-8-sig")):
        k = ident_key(row.get("記事の表記", ""))
        out.setdefault(k, row)
    return out


def judge_ref(r: Ref, pub, ledger: Ledger, known_bad: dict):
    """PubMed/Crossref の判定 pub と、台帳・既知の不合格リストから最終判定を作る。
    pub は verify_ref() の戻り値（通信失敗なら V_RETRY）。"""
    kind, reason = classify(r)
    kb = known_bad.get(ident_key(r.raw)) if known_bad else None
    if kb:
        v = {"合成疑い": V_SYNTH, "書誌誤り": V_BIB}.get(kb.get("判定", ""), V_NOLEDGER)
        note = f"再点検（{kb.get('確認日', '')}）で『{kb.get('判定', '')}』と判定済み: {kb.get('詳細', '')}"
        if kb.get("確認URL"):
            note += f" / 確認URL: {kb['確認URL']}"
        return dict(_res(v, note=note, source="既知の不合格リスト"), ledger_id="")

    if pub["verdict"] == V_OK:
        return dict(pub, ledger_id="")

    row = ledger.exact(r.raw) if ledger else None
    if row is not None:
        if pub["verdict"] == V_BIB and pub.get("diffs"):
            return dict(pub, ledger_id=row.get("ID", ""),
                        note=pub["note"] + f" ※台帳 ID {row.get('ID')} にあるが、{pub.get('source')}の書誌と一致しない")
        if pub.get("slot_conflict"):
            return dict(pub, ledger_id=row.get("ID", ""),
                        note=pub["note"] + f" ※台帳 ID {row.get('ID')} にあるが、巻号頁に別論文が載っている")
        whole = bool(kind == "book" and whole_book_title(r))
        probs = ledger.problems(row, need_chapter=(kind == "book"), whole_book=whole)
        if probs:
            return dict(_res(V_LEDGER_BAD, note=f"台帳 ID {row.get('ID')} の不備: " + "／".join(probs),
                             source="台帳"), ledger_id=row.get("ID", ""))
        res = _res(V_LEDGER_WHOLE if whole else V_LEDGER,
                   note=((f"{WARN_WHOLE_BOOK}: " if whole else "") +
                         f"台帳 ID {row.get('ID')}（{row.get('種別')}・確認 {row.get('確認日')}・"
                         f"{row.get('確認者')}）: {row.get('確認URL')}"), source="台帳")
        res["ledger_new"] = ledger.is_new(row)
        res["ledger_row"] = row
        return dict(res, ledger_id=row.get("ID", ""))

    if pub["verdict"] in (V_BIB, V_RETRY) or pub.get("slot_conflict"):
        return dict(pub, ledger_id="")

    near, score = ledger.near(r.raw) if ledger else (None, 0.0)
    if near is not None and kind == "book" and not whole_book_title(r) and not near.get("章", "").strip():
        # 章を名指しする参照が、章の無い書籍全体の台帳行に似ているだけ（例: 架空の章＋実在の書名）。
        # 「台帳の表記に合わせる」と案内すると章の確認を飛ばすことになるので、表記違いにはしない
        near = None
    if near is not None:
        return dict(_res(V_LEDGER_DIFF, note=(f"台帳 ID {near.get('ID')} に近い（一致度 {score:.2f}）。"
                                              f"台帳の表記: {near.get('記事の表記', '')[:200]}"
                                              + (f" ／ {pub.get('source')}: {pub['note']}" if pub.get("note") else "")),
                         source="台帳"), ledger_id=near.get("ID", ""))

    if pub["verdict"] == V_SYNTH:
        return dict(pub, ledger_id="")
    if pub["verdict"] == V_MISSING and kind == "article":
        return dict(pub, ledger_id="")
    note = pub.get("note") or reason or "PubMed/Crossref で照合できない"
    return dict(_res(V_NOLEDGER, note=note + f" ／ 台帳に無い（同定キー {ident_key(r.raw)}）", source=""),
                ledger_id="")


# ---------------------------------------------------------------- 実行

def collect_targets(paths, use_all):
    if use_all:
        htmls = sorted(TOPICS_DIR.rglob("*.html"))
        stems = {(p.parent, p.stem) for p in htmls}
        mds = [p for p in sorted(TOPICS_DIR.rglob("*.md")) if (p.parent, p.stem) not in stems]
        return htmls + mds
    out = []
    for p in paths:
        pp = Path(p)
        if not pp.is_absolute():
            cand = SITE_ROOT / p
            pp = cand if cand.exists() else pp
        if pp.is_dir():
            out.extend(sorted(pp.rglob("*.html")))
        else:
            out.append(pp)
    return out


def rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(SITE_ROOT))
    except Exception:
        return str(p)


MARK = {V_OK: "○", V_LEDGER: "○", V_LEDGER_WHOLE: "○", V_BIB: "△", V_SYNTH: "✖", V_MISSING: "✖",
        V_NOLEDGER: "✖", V_LEDGER_BAD: "✖", V_LEDGER_DIFF: "✖", V_RETRY: "?"}

CSV_FIELDS = ["file", "ref_no", "verdict", "authors", "title", "bib",
              "pmid", "evidence", "note", "raw",
              "category", "next_action", "ledger_id", "source", "ident_key", "warning", "changed"]

MODE_CHANGED_BANNER = (
    "【モード】変更した参照だけ止める（--changed-only）── 既存記事の部分訂正専用。新規記事では使わない"
    "（新規記事は既定の厳格モード＝記事の全参照を検査）。基準と比べて追加・変更された参照だけを不合格判定の対象にし、"
    "変更していない参照の不合格は「既存の不合格（未対応）」として件数つきで表示する。")


def ref_signature(raw: str) -> str:
    """参照の同一性（番号の振り直し・空白・記号の差は同じ、語や数字が1つでも違えば別）。"""
    return ident_norm(raw)


def load_base_refs(target: Path, base_arg):
    """基準版の参照の署名集合を返す。(集合, 説明)。基準が取れなければ (None, 理由)。"""
    import tempfile
    if base_arg:
        bp = Path(base_arg)
        if not bp.exists():
            return None, f"基準ファイルが見つかりません: {bp}"
        return {ref_signature(r.raw) for r in extract(bp)}, f"基準ファイル {bp}"
    try:
        relp = target.resolve().relative_to(SITE_ROOT).as_posix()
    except Exception:
        return None, "記事がリポジトリの外にあるため git HEAD と比べられない（--base で元ファイルを指定する）"
    try:
        cp = subprocess.run(["git", "-C", str(SITE_ROOT), "show", f"HEAD:{relp}"], capture_output=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:  # noqa: BLE001
        return None, f"git を実行できない: {e}"
    if cp.returncode != 0:
        return set(), "git HEAD に無い（新規記事）── 新規記事は厳格モードを使うこと"
    with tempfile.TemporaryDirectory() as d:
        tp = Path(d) / ("base" + target.suffix)
        tp.write_bytes(cp.stdout)
        return {ref_signature(r.raw) for r in extract(tp)}, f"git HEAD:{relp}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="参照文献の照合ゲート（PubMed＋Crossref＋確認済み台帳）")
    ap.add_argument("paths", nargs="*", help="記事HTML または md のパス（複数可）")
    ap.add_argument("--all", action="store_true", help="topics配下の全記事を対象にする")
    ap.add_argument("--dry-run", action="store_true", help="通信せず抽出・分類・台帳の有無だけ表示")
    ap.add_argument("--out", help="判定結果を書き出すCSVパス")
    ap.add_argument("--pmid-cache", help="照合結果キャッシュJSON（同じ文献を再照合しない。台帳の判定はキャッシュしない）")
    ap.add_argument("--api-key", default=os.environ.get("NCBI_API_KEY"), help="NCBI APIキー（任意）")
    ap.add_argument("--sleep", type=float, default=0.4, help="リクエスト間隔秒（既定0.4=2.5req/s）")
    ap.add_argument("--quiet-ok", action="store_true", help="OK/台帳OK の明細を出さない（台帳合格・警告の一覧は必ず出す）")
    ap.add_argument("--ledger", default=str(LEDGER_PATH), help="確認済み台帳CSV（既定 scripts/refs_ledger.csv）")
    ap.add_argument("--known-bad", default=str(KNOWN_BAD_PATH),
                    help="既知の不合格リストCSV（PawMedical_HQ 側。無ければ読まない）")
    ap.add_argument("--no-crossref", action="store_true", help="Crossref の予備照合をしない（非推奨）")
    ap.add_argument("--changed-only", action="store_true",
                    help="既存記事の部分訂正専用: 基準と比べて追加・変更された参照だけを不合格判定の対象にする（新規記事では使わない）")
    ap.add_argument("--base", help="--changed-only の基準ファイル（省略時は git HEAD の同じ記事。対象は1本だけ）")
    args = ap.parse_args(argv)

    if args.base and not args.changed_only:
        print("--base は --changed-only と一緒に使います。", file=sys.stderr)
        return 2
    targets = collect_targets(args.paths, args.all)
    if not targets:
        print("対象がありません。記事パスを指定するか --all を付けてください。", file=sys.stderr)
        return 2
    if args.changed_only and args.base and len(targets) != 1:
        print("--base を指定するときは、対象の記事を1本だけにしてください。", file=sys.stderr)
        return 2
    if args.changed_only:
        print(MODE_CHANGED_BANNER)
    else:
        print("【モード】厳格（既定）── 記事の全参照を検査し、1件でも不合格があれば止める。新規記事は必ずこのモード。")

    try:
        ledger = load_ledger(Path(args.ledger) if args.ledger else None)
        known_bad = load_known_bad(Path(args.known_bad) if args.known_bad else None)
    except Exception as e:  # noqa: BLE001
        print(f"台帳の読込に失敗しました: {e}", file=sys.stderr)
        return 2
    for w in ledger.warnings:
        print(f"[ledger] {w}", file=sys.stderr)

    cache = {}
    cache_path = Path(args.pmid_cache) if args.pmid_cache else None
    if cache_path and cache_path.exists():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            loaded = {}
        if loaded.get("_version") == CACHE_VERSION:
            cache = loaded
        elif loaded:
            print(f"[cache] 判定ロジック版数が違うため破棄して再照合します "
                  f"(cache={loaded.get('_version')} / script={CACHE_VERSION}): {cache_path}",
                  file=sys.stderr)

    pm = None if args.dry_run else Pubmed(sleep=args.sleep, api_key=args.api_key)
    cr = None if (args.dry_run or args.no_crossref) else Crossref()
    rows = []
    totals = {v: 0 for v in ALL_VERDICTS}
    n_extracted = 0
    missing_refs_files = []
    ledger_hits = []
    whole_book_warn = []
    changed_fail = 0
    existing_fail = []
    n_changed = 0

    try:
        for path in targets:
            if not path.exists():
                print(f"[skip] ファイルが見つかりません: {path}", file=sys.stderr)
                continue
            refs = [parse_ref(r) for r in extract(path)]
            n_extracted += len(refs)
            print(f"\n=== {rel(path)} ── 参照論文 {len(refs)}件 ===")
            base_sigs = None
            if args.changed_only:
                base_sigs, base_desc = load_base_refs(path, args.base)
                if base_sigs is None:
                    print(f"  ✖ 基準を取得できません: {base_desc}", file=sys.stderr)
                    return 2
                print(f"  基準: {base_desc}（基準の参照 {len(base_sigs)}件）")
            if not refs:
                missing_refs_files.append(rel(path))
                print("  ⚠ 参照論文セクションが空、または抽出できませんでした")
                continue

            for r in refs:
                changed = True if base_sigs is None else (ref_signature(r.raw) not in base_sigs)
                if args.changed_only and changed:
                    n_changed += 1
                ch_label = "" if not args.changed_only else ("追加・変更" if changed else "変更なし")
                if args.dry_run:
                    kind, reason = classify(r)
                    led = ledger.exact(r.raw)
                    led_s = "台帳なし"
                    whole = bool(kind == "book" and whole_book_title(r))
                    if led is not None:
                        probs = ledger.problems(led, need_chapter=(kind == "book"), whole_book=whole)
                        led_s = f"台帳 ID {led.get('ID')}" + (f"（不備: {'／'.join(probs)}）" if probs else "")
                    print(f"  [{r.num}] 著者: {r.authors or '-'}")
                    print(f"       タイトル: {r.title or '-'}")
                    print(f"       書誌: {r.bib_str() or '-'}")
                    print(f"       分類: {kind}{'（書籍全体）' if whole else ''}{(' / ' + reason) if reason else ''}"
                          f" / {led_s}{(' / ' + ch_label) if ch_label else ''}")
                    rows.append({
                        "file": rel(path), "ref_no": r.num, "verdict": "(dry-run)",
                        "authors": r.authors, "title": r.title, "bib": r.bib_str(),
                        "pmid": "", "evidence": "", "note": f"{kind} {reason} {led_s}".strip(),
                        "raw": r.raw, "category": "", "next_action": "",
                        "ledger_id": led.get("ID", "") if led is not None else "",
                        "source": "", "ident_key": ident_key(r.raw),
                        "warning": WARN_WHOLE_BOOK if whole else "", "changed": ch_label,
                    })
                    continue

                key = r.key()
                pub = cache.get(key)
                cached = pub is not None
                if not cached:
                    try:
                        pub = verify_ref(r, pm, cr)
                    except EutilsError as e:
                        time.sleep(5)
                        try:  # 通信障害は1回だけ丸ごとリトライする
                            pub = verify_ref(r, pm, cr)
                        except EutilsError:
                            pub = _res(V_RETRY, note=f"PubMedに到達できず未検証: {e}", source="")
                    if pub["verdict"] != V_RETRY:
                        cache[key] = pub
                res = judge_ref(r, pub, ledger, known_bad)
                v = res["verdict"]
                totals[v] = totals.get(v, 0) + 1
                if v in (V_LEDGER, V_LEDGER_WHOLE):
                    ledger_hits.append((rel(path), r, res))
                if v == V_LEDGER_WHOLE:
                    whole_book_warn.append((rel(path), r, res))
                if v not in PASS_VERDICTS:
                    if changed:
                        changed_fail += 1
                    else:
                        existing_fail.append((rel(path), r, v))

                if v in PASS_VERDICTS and args.quiet_ok:
                    pass
                else:
                    tag = "(cache)" if cached else ""
                    exist = "【既存の不合格（未対応）】" if (args.changed_only and not changed and v not in PASS_VERDICTS) else ""
                    print(f"  {MARK.get(v, '?')} [{r.num}] {v} {tag}{exist}{('（' + ch_label + '）') if ch_label else ''}")
                    print(f"       記事: {r.raw[:160]}")
                    if res.get("evidence"):
                        print(f"       照合先: {res['evidence']}")
                    if res.get("note"):
                        print(f"       備考: {res['note']}")
                    if v not in PASS_VERDICTS:
                        print(f"       理由: {CATEGORY.get(v, v)}")
                        print(f"       次の一手: {NEXT_ACTION.get(v, '')}")

                rows.append({
                    "file": rel(path), "ref_no": r.num, "verdict": v,
                    "authors": r.authors, "title": r.title, "bib": r.bib_str(),
                    "pmid": res.get("pmid", ""), "evidence": res.get("evidence", ""),
                    "note": res.get("note", ""), "raw": r.raw,
                    "category": "" if v in PASS_VERDICTS else CATEGORY.get(v, v),
                    "next_action": "" if v in PASS_VERDICTS else NEXT_ACTION.get(v, ""),
                    "ledger_id": res.get("ledger_id", ""), "source": res.get("source", ""),
                    "ident_key": ident_key(r.raw),
                    "warning": WARN_WHOLE_BOOK if v == V_LEDGER_WHOLE else "",
                    "changed": ch_label,
                })
    finally:
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache["_version"] = CACHE_VERSION
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            w.writerows(rows)
        print(f"\nCSV: {out_path}")

    print("\n" + "=" * 60)
    print(f"対象記事 {len(targets)}本 / 抽出文献 {n_extracted}件")
    if missing_refs_files:
        print(f"参照論文セクションが空の記事: {len(missing_refs_files)}本")
    if args.dry_run:
        print("dry-run のため判定は行っていません。")
        return 0

    # 台帳で合格した文献は、件数に関わらず必ず一覧で出す（台帳への追記が黙って効かないように）
    print(f"\n台帳で合格した文献: {len(ledger_hits)}件（台帳: {rel(Path(args.ledger))}）")
    n_new = 0
    for fpath, r, res in ledger_hits:
        row = res.get("ledger_row") or {}
        flag = {True: "★未コミットの新規・変更行", False: "", None: "（git で差分を確認できず）"}[res.get("ledger_new")]
        if res.get("ledger_new"):
            n_new += 1
        print(f"  {flag} ID {row.get('ID')} | {fpath} [{r.num}] | 確認 {row.get('確認日')} "
              f"{row.get('確認者', '')[:40]} | {row.get('確認URL', '')[:120]}")
    if ledger.baseline is None:
        print("  ※ git の HEAD と比較できないため、新規・変更の行を判別できませんでした。上の全件を確認すること。")
    else:
        print(f"  うち今回新たに台帳扱いになった（HEAD に無い・変更された行）: {n_new}件")
        if n_new:
            print("  ★の行は、追記した人が確認URLを開いて照合した記録（報告）があるかを確かめてから commit すること。")

    # 書籍全体の引用は合格だが、警告として必ず一覧に出す
    print(f"\n⚠ 警告「{WARN_WHOLE_BOOK}」: {len(whole_book_warn)}件（ゲートの不合格件数には入れない）")
    for fpath, r, res in whole_book_warn:
        print(f"  {fpath} [{r.num}] {r.raw[:120]}")

    print("\n" + "-" * 60)
    print(f"  合格: OK {totals[V_OK]} / 台帳OK {totals[V_LEDGER]} / 台帳OK（書籍全体・警告つき） {totals[V_LEDGER_WHOLE]}")
    print(f"  不合格: 合成疑い {totals[V_SYNTH]} / 書誌誤り {totals[V_BIB]} / 不在 {totals[V_MISSING]} / "
          f"台帳なし {totals[V_NOLEDGER]} / 台帳不備 {totals[V_LEDGER_BAD]} / "
          f"台帳表記違い {totals[V_LEDGER_DIFF]} / 要再照合 {totals[V_RETRY]}")
    cats = {}
    for v in FAIL_VERDICTS:
        cats[CATEGORY[v]] = cats.get(CATEGORY[v], 0) + totals[v]
    print("  不合格の理由別: " + " / ".join(f"{k} {n}" for k, n in cats.items()))
    if pm:
        print(f"  E-utilities 呼び出し {pm.calls}回" + (f" / Crossref {cr.calls}回" if cr else ""))

    if args.changed_only:
        print(f"\n  追加・変更された参照: {n_changed}件 / うち不合格 {changed_fail}件")
        print(f"  既存の不合格（未対応）: {len(existing_fail)}件" +
              ("（変更していない参照。この訂正では止めないが、残っている）" if existing_fail else ""))
        for fpath, r, v in existing_fail:
            print(f"    {fpath} [{r.num}] {v}: {r.raw[:100]}")
        print("  " + MODE_CHANGED_BANNER.split("──")[0].strip() + " で実行した結果です。")
        if changed_fail:
            print(f"\n❌ ゲート不合格（変更した参照だけ止めるモード）: 追加・変更した参照の不合格が {changed_fail}件。")
            print(f"   台帳に無い文献の確認と追記の手順: {LEDGER_GUIDE}")
            return 1
        if existing_fail:
            print(f"\n⚠ 追加・変更した参照は合格。ただし既存の不合格（未対応）が {len(existing_fail)}件残っており、全件合格ではない。")
            return 0
        print("\n✅ 全件合格: 追加・変更した参照も既存の参照も、すべて OK または 台帳OK。")
        return 0

    ng = sum(totals[v] for v in FAIL_VERDICTS)
    if ng:
        print(f"\n❌ ゲート不合格: 不合格の文献が {ng}件。公開（git commit）前に修正すること。")
        print(f"   台帳に無い文献の確認と追記の手順: {LEDGER_GUIDE}")
        return 1
    print("\n✅ ゲート合格: 全文献が OK または 台帳OK" + (f"（書籍全体の引用の警告 {len(whole_book_warn)}件）" if whole_book_warn else "") + "。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

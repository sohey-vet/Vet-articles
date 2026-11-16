# -*- coding: utf-8 -*-
"""verify_refs.py の回帰テスト（2026-11-16 改修）。

    python scripts/tests/test_verify_refs.py            # オフライン（保存済みの応答で回す）
    VR_RECORD=1 python scripts/tests/test_verify_refs.py # 実通信して応答を保存し直す

    VR_MODULE=<path>  … 検査する verify_refs.py を差し替える（作業コピーの検査用）

テストの例文は 2026-11-16「対象外分類の再点検」の判定済み文献から採った:
  - 素通りしていた合成疑い10件（旧版は「対象外」でゲートを通した）
  - 従来から検出していた合成疑い3件
  - 誤検出4種類（Suppl／PubMed非収載号／題名完全一致なのに★最重症／ウムラウト）＋ e-location 頁
旧版との比較（再現テスト）は、git に残る旧版（blob 986f36de）を取り出して同じ応答で回す。
"""
import contextlib
import gzip
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
SITE = SCRIPTS.parent
FIXTURE = HERE / "fixtures" / "http_responses.json.gz"
MODULE_PATH = Path(os.environ.get("VR_MODULE", SCRIPTS / "verify_refs.py")).resolve()
OLD_BLOB = "986f36dede25e47fe0c55d1887daa62d210e0580"   # 改修前の verify_refs.py（2026-09-09版）
RECORD = os.environ.get("VR_RECORD") == "1"
_REAL_URLOPEN = urllib.request.urlopen   # T01 が旧版のために urlopen を差し替えるので、先に掴んでおく


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


vr = load_module(MODULE_PATH, "vr_under_test")


class Replay:
    """保存済みの HTTP 応答を返す。RECORD 時は実通信して保存する。"""

    def __init__(self, path):
        self.path = path
        self.data = {}
        if path.exists():
            self.data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        self.dirty = False
        self.missing = []

    def get(self, url, timeout=30):
        if url in self.data:
            return self.data[url]
        if not RECORD:
            self.missing.append(url)
            raise RuntimeError(f"保存済みの応答がありません: {url[:200]}")
        time.sleep(0.4)
        req = urllib.request.Request(url, headers={"User-Agent": vr.USER_AGENT})
        with _REAL_URLOPEN(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
        self.data[url] = body
        self.dirty = True
        return body

    def save(self):
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_bytes(gzip.compress(
                json.dumps(self.data, ensure_ascii=False, sort_keys=True).encode("utf-8"), 9))


REPLAY = Replay(FIXTURE)
vr.HTTP_GET = REPLAY.get
LEDGER = vr.load_ledger(SCRIPTS / "refs_ledger.csv", use_git=False)
KNOWN_BAD = vr.load_known_bad(vr.KNOWN_BAD_PATH)


def mkref(raw, em=None):
    r = vr.Ref(1, raw)
    r.em_journals = em or []
    return vr.parse_ref(r)


def clients():
    return (vr.Pubmed(sleep=0.0, retry_sleep=0.0), vr.Crossref(sleep=0.0, retry_sleep=0.0))


def judge(raw, ledger=None, known_bad=None, em=None):
    r = mkref(raw, em)
    pm, cr = clients()
    try:
        pub = vr.verify_ref(r, pm, cr)
    except vr.EutilsError as e:
        pub = vr._res(vr.V_RETRY, note=str(e))
    return vr.judge_ref(r, pub, LEDGER if ledger is None else ledger,
                        {} if known_bad is None else known_bad)


# ---- 判定済みの例文（01_再点検一覧.csv / 03_verify_refs実行結果.csv の表記そのまま）----
SYNTH_SLIPPED = {   # 旧版で「対象外」＝ゲート素通りだった合成疑い10件
    "周術期の抗菌薬[2] 存在しないWSAVAガイドライン":
        "WSAVA Global Guidelines for the Use of Antimicrobials in Companion Animals. J Small Anim Pract 2020;61(7):E1-E37.",
    "周術期の輸液管理[5] SACCMに無い章":
        "Byers CG. Fluid therapy — current trends. In: Small Animal Critical Care Medicine , 3rd ed. Silverstein DC, Hopper K, eds. Elsevier, 2023:373-380.",
    "気道緊急[4] SACCM 2版に無い章":
        "Holt DE, Harvey CE. Upper airway obstruction surgery. In: Silverstein DC, Hopper K, eds. Small Animal Critical Care Medicine , 2nd ed. Elsevier, 2015:63-67.",
    "BOAS[5] BSAVA麻酔マニュアルに無い章":
        "BSAVA Manual of Canine and Feline Anaesthesia and Analgesia, 3rd ed. Chapter: Anaesthesia for specific breeds and conditions. 2016.",
    "尿石症[5] Bartges & Polzinに無い章":
        "Lulich JP et al. Nonsurgical removal of uroliths from the urinary tract. In: Bartges & Polzin (eds), Nephrology and Urology of Small Animals . 2011.",
    "外傷[1] SACCMに無い章":
        "Silverstein DC, Hopper K. Trauma. In: Small Animal Critical Care Medicine . 3rd ed. 2022.",
    "ショック時の輸液戦略[4] TVPに無い記事":
        "Mazzaferro EM. Update on Hypertonic Saline Use in the Treatment of Severe Hypovolemia and Shock. Today's Veterinary Practice, 2023.",
    "溺水[5] SACCMに無い章":
        "Guillaumin J, Hopper K. Disorders of Oxygen Transport. In: Silverstein DC, Hopper K. Small Animal Critical Care Medicine, 3rd ed. Elsevier , 2023.",
    "維持輸液[4] SACCMに無い章（周術期の輸液管理[5]と同文）":
        "Byers CG. Fluid therapy — current trends. In: Small Animal Critical Care Medicine , 3rd ed. Silverstein DC, Hopper K, eds. Elsevier, 2023:373-380.",
    "輸液の基本[5] 存在しないAAHA supplement":
        "Fluid administration in cats with hypovolemic shock (2024). AAHA guidelines supplement",
}
SYNTH_DETECTED = {  # 旧版でも検出していた合成疑い
    "CPR[1]": ("RECOVER 2024 CPR Guidelines - Evidence and Knowledge Gap Analysis, JVECC , 2024.", ["JVECC"]),
    "CPR[2]": ("Updates on Basic Life Support and Advanced Life Support in Dogs and Cats (RECOVER Initiative, 2024).", []),
    "猫の喘息[6]": ("ISFM Consensus Guidelines on the Practical Management of Feline Lower Airway Disease. J Feline Med Surg 2021.", ["J Feline Med Surg"]),
}
FP_SUPPL = {
    "心臓病と麻酔[5]": "Jackson BL, Adin DB, Lehmkuhl LB. Effect of atenolol on heart rate, arrhythmias, blood pressure, and dynamic left ventricular outflow tract obstruction in cats with subclinical hypertrophic cardiomyopathy. J Vet Cardiol 2015;17 Suppl 1:S296-S305.",
    "猫のHCM[2]": "Hogan DF, Fox PR, Jacob K, et al. Secondary prevention of cardiogenic arterial thromboembolism in the cat: The double-blind, randomized, positive-controlled feline arterial thromboembolism; clopidogrel vs. aspirin trial (FAT CAT). J Vet Cardiol 2015;17 Suppl 1:S306-S317.",
    "AKI vs CKD[4]": "Segev G, Cowgill LD, Heiene R, et al. Consensus recommendations for immunosuppressive treatment of dogs with glomerular disease based on established pathology. J Vet Intern Med 2013;27 Suppl 1:S44-S54.",
    "ワクチン[14]": "Burkitt-Creedon JM, Mandell DC, Thawley VJ, et al. RECOVER Guidelines: First Aid. Evidence, treatment recommendations, knowledge gap analysis, and clinical guidelines for acute allergy and anaphylaxis in dogs and cats. J Vet Emerg Crit Care (San Antonio) . 2026;36(Suppl 1):S63-S89.",
}
FP_NOT_INDEXED = {
    "猫の尿道閉塞[1] JVECC 2003": "Lee JA, Drobatz KJ. Characterization of the clinical characteristics, electrolytes, acid-base, and renal parameters in male cats with urethral obstruction (2003). J Vet Emerg Crit Care 2003;13(4):227-233.",
    "電解質異常[1] JVECC 2008": "Tag TL, Day TK. Electrocardiographic assessment of hyperkalemia in dogs and cats. J Vet Emerg Crit Care 2008;18(1):61-67.",
    "熱中症[5] JVECC 2006": "Johnson SI, McMichael M, White G. Heatstroke in small animal medicine: a clinical practice review. J Vet Emerg Crit Care 2006;16(2):112-119.",
    "外耳炎[2] In Practice": "Nuttall T. Successful management of otitis externa. In Practice 2016;38(suppl 2):17-21.",
    "多発性関節炎[5] JSAP 1988": "Bennett D, Taylor DJ. Bacterial infective arthritis in the dog. J Small Anim Pract 1988;29(4):207-230.",
}
FP_STAR = "van Sluijs FJ, de Vries HW, De Bruijne JJ, van den Brom WE. Capillary and venous blood compared with arterial blood in the measurement of acid-base and blood gas status of dogs. Am J Vet Res 1983;44(3):459-462."
FP_UMLAUT = "Dorsch R et al. Feline lower urinary tract disease in a German cat population: a retrospective analysis of demographic data, causes, and clinical signs (2014). Tierärztl Prax Ausg K Kleintiere Heimtiere 2014;42(4):231-239."
FP_ELOCATION = {
    "ワクチン[10] Vet Sci 737": "Janowitz L, Abd El Wahed A, Truyen U, Hofmann-Lehmann R, Spiri AM. Antibody titer testing in dogs: evaluation of three point-of-care tests for canine core vaccine antigens compared to virus neutralization. Vet Sci . 2025;12(8):737.",
    "FIP[4] Viruses 452": "Tasker S, Spiri AM, Hartmann K, et al. Update on Treatment of Feline Infectious Peritonitis: European Advisory Board on Cat Diseases (ABCD) Guidelines. Viruses 2026;18(4):452. doi:10.3390/v18040452",
    "リンパ腫[3] Animals 2994": "Kim TH, Song WJ, Ryu MO, et al. Clinical Outcome of Multicentric Lymphoma Treated with Cyclophosphamide, Doxorubicin, Vincristine, and Prednisolone (CHOP) in Small Breed Dogs. Animals (Basel) 2024;14(20):2994.",
}
LEDGER_WEB = {   # PubMed非収載で、台帳に確認URLつきで載っている実在資料（旧版は合成疑い/不在と誤検出）
    "フィラリア予防[1] AHS": "American Heartworm Society. Current Canine Guidelines for the Prevention, Diagnosis, and Management of Heartworm ( Dirofilaria immitis ) Infection in Dogs. AHS; 2020.",
    "療法食[1] IRIS": "IRIS (International Renal Interest Society). Treatment Recommendations for CKD in Cats & Dogs. 2023.",
    "犬のDCM[6] FDA": "FDA. FDA Investigation into Potential Link between Certain Diets and Canine Dilated Cardiomyopathy. 2019 Update.",
}
REAL_BIB_ERROR = {  # 従来から書誌誤りとして検出していた本物の誤り（改修後も検出し、ゲート不合格にする）
    "BOAS[4] 誌名略記の誤り": ("Meola SD. Brachycephalic airway syndrome. Topics Companion Anim Med , 2013;28(3):91-96.", ["Topics Companion Anim Med"]),
}
BOOK_WHOLE = "Silverstein DC, Hopper K, eds. Small Animal Critical Care Medicine. 3rd ed. St. Louis: Elsevier; 2023."
BOOK_CHAPTER_OK = "KuKanich B, Wiese AJ. Opioids. In: Grimm KA et al, eds. Veterinary Anesthesia and Analgesia , 5th ed. Wiley, 2015:207-226."


class T01_Reproduce_OldVersion(unittest.TestCase):
    """再現: 改修前の版では、合成疑い10件がゲートを素通りし、正しい文献が誤検出される。"""

    @classmethod
    def setUpClass(cls):
        try:
            src = subprocess.run(["git", "-C", str(SITE), "cat-file", "-p", OLD_BLOB],
                                 capture_output=True, timeout=20).stdout
        except Exception:
            src = b""
        if not src:
            raise unittest.SkipTest("改修前の版を git から取り出せない")
        cls.tmp = tempfile.TemporaryDirectory()
        p = Path(cls.tmp.name) / "verify_refs_old.py"
        p.write_bytes(src)
        cls.old = load_module(p, "vr_old")

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=30):
            return _Resp(REPLAY.get(req.full_url).encode("utf-8"))
        cls.old.urllib.request.urlopen = fake_urlopen
        cls.old.time.sleep = lambda s: None

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def old_verdict(self, raw, em=None):
        r = self.old.Ref(1, raw)
        r.em_journals = em or []
        r = self.old.parse_ref(r)
        try:
            return self.old.verify_ref(r, self.old.Pubmed(sleep=0))["verdict"]
        except self.old.EutilsError:
            return "要再照合"

    def test_synth_slipped_through_as_out_of_scope(self):
        for name, raw in SYNTH_SLIPPED.items():
            with self.subTest(name):
                v = self.old_verdict(raw)
                self.assertEqual(v, "対象外")
                self.assertNotIn(v, ("合成疑い", "不在", "要再照合"))  # ＝旧ゲートは合格

    def test_old_false_positives(self):
        for name, raw in list(FP_SUPPL.items()) + [("ウムラウト", FP_UMLAUT)]:
            with self.subTest(name):
                self.assertEqual(self.old_verdict(raw), "書誌誤り")
        for name, raw in FP_NOT_INDEXED.items():
            with self.subTest(name):
                self.assertEqual(self.old_verdict(raw), "合成疑い")
        self.assertEqual(self.old_verdict(FP_STAR), "合成疑い")


class T02_SynthNowFails(unittest.TestCase):
    """修正後: 素通りしていた合成疑いが不合格になる（既知の不合格リストが無くても）。"""

    def test_slipped_fail_without_known_bad(self):
        for name, raw in SYNTH_SLIPPED.items():
            with self.subTest(name):
                res = judge(raw)
                self.assertIn(res["verdict"], vr.FAIL_VERDICTS, res)

    def test_slipped_classified_as_synth_with_known_bad(self):
        if not KNOWN_BAD:
            self.skipTest("既知の不合格リストが無い環境")
        for name, raw in SYNTH_SLIPPED.items():
            with self.subTest(name):
                self.assertEqual(judge(raw, known_bad=KNOWN_BAD)["verdict"], vr.V_SYNTH)

    def test_previously_detected_still_detected(self):
        for name, (raw, em) in SYNTH_DETECTED.items():
            with self.subTest(name):
                res = judge(raw, em=em)
                self.assertIn(res["verdict"], vr.FAIL_VERDICTS, res)

    def test_real_bib_error_still_detected(self):
        for name, (raw, em) in REAL_BIB_ERROR.items():
            with self.subTest(name):
                res = judge(raw, em=em)
                self.assertEqual(res["verdict"], vr.V_BIB, res)
                self.assertIn("誌名", res["note"])


class T03_FalsePositivesFixed(unittest.TestCase):
    """修正後: 誤検出していた正しい文献が合格になる。"""

    def test_suppl(self):
        for name, raw in FP_SUPPL.items():
            with self.subTest(name):
                res = judge(raw, ledger=vr.Ledger([]))
                self.assertEqual(res["verdict"], vr.V_OK, res)

    def test_not_indexed_issue_crossref(self):
        for name, raw in FP_NOT_INDEXED.items():
            with self.subTest(name):
                res = judge(raw, ledger=vr.Ledger([]))
                self.assertEqual(res["verdict"], vr.V_OK, res)
                self.assertEqual(res["source"], "Crossref")

    def test_star_with_identical_title(self):
        res = judge(FP_STAR, ledger=vr.Ledger([]))
        self.assertEqual(res["verdict"], vr.V_OK, res)

    def test_abbreviated_title_on_exact_slot(self):
        # 改修途中の通し実行で見つかった誤検出: 実際の題名に委員名簿まで入っているため一致度が低く★最重症になった
        raw = ("Mathews K et al. WSAVA Guidelines for Recognition, Assessment and Treatment of Pain. "
               "J Small Anim Pract 2014;55(6):E10-E68.")
        self.assertEqual(judge(raw, ledger=vr.Ledger([]))["verdict"], vr.V_OK)
        self.assertFalse(vr.title_contained("WSAVA guidelines for antimicrobial use in companion animals",
                                            "Guidelines for recognition, assessment and treatment of pain"))

    def test_umlaut(self):
        res = judge(FP_UMLAUT, ledger=vr.Ledger([]))
        self.assertEqual(res["verdict"], vr.V_OK, res)

    def test_elocation_pages(self):
        for name, raw in FP_ELOCATION.items():
            with self.subTest(name):
                self.assertEqual(judge(raw, ledger=vr.Ledger([]))["verdict"], vr.V_OK)

    def test_web_resources_pass_only_via_ledger(self):
        for name, raw in LEDGER_WEB.items():
            with self.subTest(name):
                self.assertEqual(judge(raw)["verdict"], vr.V_LEDGER)
                self.assertIn(judge(raw, ledger=vr.Ledger([]))["verdict"], vr.FAIL_VERDICTS)


class T04_NoNewBlindSpots(unittest.TestCase):
    """直したことで本物の不一致を見逃さない（オフライン・合成データ）。"""

    def actual(self, **kw):
        s = {"pmid": "1", "title": "Effect of atenolol in cats", "journal": "J Vet Cardiol",
             "fulljournal": "", "volume": "17 Suppl 1", "issue": "", "pages": "S296-305",
             "year": "2015", "authors": ["Jackson BL"], "first_author": "Jackson BL"}
        s.update(kw)
        return s

    def diffs(self, raw, **kw):
        return vr.compare_bib(mkref(raw), self.actual(**kw))

    def test_suppl_matches(self):
        self.assertEqual(self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17 Suppl 1:S296-S305."), [])
        self.assertEqual(self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17(Suppl 1):S296-S305."), [])

    def test_suppl_number_mismatch(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17 Suppl 2:S296-S305.")
        self.assertTrue(any("補遺号" in x for x in d), d)

    def test_suppl_missing_in_article(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17:S296-S305.")
        self.assertTrue(any("補遺号" in x for x in d), d)

    def test_suppl_volume_mismatch(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;18 Suppl 1:S296-S305.")
        self.assertTrue(any(x.startswith("巻") for x in d), d)

    def test_suppl_page_mismatch(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17 Suppl 1:S306-S317.")
        self.assertTrue(any(x.startswith("頁") for x in d), d)

    def test_issue_mismatch(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. J Vet Cardiol 2015;17(3):296-305.",
                       volume="17", issue="2", pages="296-305")
        self.assertTrue(any(x.startswith("号") for x in d), d)

    def test_umlaut_does_not_hide_other_journal(self):
        d = self.diffs("Jackson BL. Effect of atenolol in cats. Berl Münch Tierärztl Wochenschr 2015;17 Suppl 1:S296.",
                       journal="Tierarztl Prax Ausg K Kleintiere Heimtiere")
        self.assertTrue(any(x.startswith("誌名") for x in d), d)

    def test_elocation_mismatch(self):
        self.assertFalse(vr.pages_equal("738", "doi: 10.3390/vetsci12080737"))
        self.assertTrue(vr.pages_equal("737", "doi: 10.3390/vetsci12080737"))
        self.assertFalse(vr.pages_equal("", "doi: 10.3390/vetsci12080737"))
        self.assertTrue(vr.pages_equal("aalaf017", "doi: 10.1093/jvimsj/aalaf017"))    # 英数字の論文番号
        self.assertFalse(vr.pages_equal("aalaf018", "doi: 10.1093/jvimsj/aalaf017"))

    def test_title_candidates_do_not_rescue_fake_title(self):
        real = "Capillary and venous blood compared with arterial blood in the measurement of acid-base and blood gas status of dogs"
        fake = "van Sluijs FJ, de Vries HW. Arterial lactate as a prognostic marker in canine shock"
        self.assertLess(vr.title_score(fake, real), 0.85)

    def test_author_initials_ed_not_book(self):
        r = mkref("Garner SD, Laughrun ED. Intravenous Allogeneic Mesenchymal Stem Cell Therapy for Canine "
                  "Immune-Mediated Hemolytic Anemia. Animals 2024;14(1):1.")
        self.assertEqual(vr.classify(r)[0], "article")
        self.assertEqual(vr.classify(mkref(BOOK_WHOLE))[0], "book")
        self.assertEqual(vr.classify(mkref("Saunders AB, Gordon SG. Pimobendan in dogs. J Vet Intern Med 2014;28(1):1-5."))[0], "article")

    def test_van_parse(self):
        r = mkref(FP_STAR)
        self.assertTrue(r.authors.startswith("van Sluijs FJ"), r.authors)
        self.assertEqual(r.first_author, "van Sluijs FJ")
        self.assertTrue(r.title.startswith("Capillary"), r.title)


class T05_Ledger(unittest.TestCase):
    """台帳: 照合できない文献は台帳に載っているときだけ合格。書籍は章・頁まで。追加は必ず見える。"""

    def row(self, raw, **kw):
        d = {f: "" for f in vr.LEDGER_FIELDS}
        d.update({"ID": "T001", "同定キー": vr.ident_key(raw), "記事の表記": raw, "種別": "Web",
                  "確認URL": "https://example.org/doc", "確認した書誌": "発行元ページで照合",
                  "確認日": "2026-11-16", "確認者": "テスト"})
        d.update(kw)
        return d

    def nopub(self, raw):
        r = mkref(raw)
        return r, vr._res(vr.V_NOLEDGER, note="照合不能", source="")

    def test_ident_norm(self):
        a = "Dorsch R. Tierärztl Prax , 2014;42(4):231–239."
        b = "Dorsch R. Tierarztl Prax, 2014;42(4):231-239"
        self.assertEqual(vr.ident_key(a), vr.ident_key(b))
        self.assertNotEqual(vr.ident_key(a), vr.ident_key(b.replace("231", "232")))

    def test_not_in_ledger_fails(self):
        raw = "Example Society. Example Statement on Something. 2024."
        r, pub = self.nopub(raw)
        res = vr.judge_ref(r, pub, vr.Ledger([]), {})
        self.assertEqual(res["verdict"], vr.V_NOLEDGER)
        self.assertEqual(vr.CATEGORY[res["verdict"]], vr.C_NOLEDGER)

    def test_in_ledger_passes(self):
        raw = "Example Society. Example Statement on Something. 2024."
        r, pub = self.nopub(raw)
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw)], baseline=set()), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER)
        self.assertTrue(res["ledger_new"])   # HEAD に無い行は「新たに台帳扱い」として必ず出る

    def test_committed_row_not_new(self):
        raw = "Example Society. Example Statement on Something. 2024."
        row = self.row(raw)
        r, pub = self.nopub(raw)
        res = vr.judge_ref(r, pub, vr.Ledger([row], baseline={vr.Ledger.fingerprint(row)}), {})
        self.assertFalse(res["ledger_new"])

    def test_row_without_url_or_confirmer_fails(self):
        raw = "Example Society. Example Statement on Something. 2024."
        r, pub = self.nopub(raw)
        for kw in ({"確認URL": ""}, {"確認者": ""}, {"確認日": "2026/11/16"}, {"確認した書誌": ""},
                   {"同定キー": "0000000000000000"}, {"種別": "その他"}):
            with self.subTest(kw):
                res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw, **kw)]), {})
                self.assertEqual(res["verdict"], vr.V_LEDGER_BAD, res)

    def test_book_chapter_needs_chapter_and_pages(self):
        raw = BOOK_CHAPTER_OK
        r, pub = mkref(raw), vr.verify_ref(mkref(raw), None, None)
        self.assertEqual(pub["verdict"], vr.V_NOLEDGER)   # 書籍は PubMed を叩かない
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw, 種別="書籍", 正式名称="VAA", 発行団体・出版社="Wiley",
                                                       年="2015", 版="5版")]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER_BAD)    # 章を名指ししているのに台帳に章が無い
        self.assertIn("章", res["note"])
        # 種別を Web と偽っても、記事側が書籍なら章・頁を要求する
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw, 種別="Web")]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER_BAD)
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw, 種別="書籍", 章="Opioids", 頁="207-226")]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER)

    def test_whole_book_needs_title_publisher_year_edition(self):
        r, pub = mkref(BOOK_WHOLE), vr.verify_ref(mkref(BOOK_WHOLE), None, None)
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(BOOK_WHOLE, 種別="書籍")]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER_BAD)
        for f in ("正式名称", "発行団体・出版社", "年", "版"):
            self.assertIn(f, res["note"])
        full = dict(種別="書籍", 正式名称="Small Animal Critical Care Medicine", 発行団体・出版社="Elsevier",
                    年="2023", 版="3版")
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(BOOK_WHOLE, **full)]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER_WHOLE)
        self.assertIn(vr.V_LEDGER_WHOLE, vr.PASS_VERDICTS)
        self.assertIn(vr.WARN_WHOLE_BOOK, res["note"])
        full["版"] = ""
        self.assertEqual(vr.judge_ref(r, pub, vr.Ledger([self.row(BOOK_WHOLE, **full)]), {})["verdict"], vr.V_LEDGER_BAD)

    def test_real_ledger_book_chapter(self):
        self.assertEqual(judge(BOOK_CHAPTER_OK)["verdict"], vr.V_LEDGER)
        self.assertEqual(judge(BOOK_WHOLE)["verdict"], vr.V_LEDGER_WHOLE)

    def test_near_match_is_notation_diff(self):
        raw = "Example Society. Example Statement on Something important for dogs and cats. 2024."
        variant = "Example Society. Example Statement on Something important for dogs & cats. 2023."
        r, pub = self.nopub(variant)
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw)]), {})
        self.assertEqual(res["verdict"], vr.V_LEDGER_DIFF)
        self.assertEqual(vr.CATEGORY[res["verdict"]], vr.C_DIFF)

    def test_ledger_does_not_override_concrete_bib_error(self):
        raw = REAL_BIB_ERROR["BOAS[4] 誌名略記の誤り"][0]
        res = judge(raw, ledger=vr.Ledger([self.row(raw, 種別="論文")]), em=["Topics Companion Anim Med"])
        self.assertEqual(res["verdict"], vr.V_BIB)

    def test_known_bad_wins(self):
        raw = "Example Society. Example Statement on Something. 2024."
        r, pub = self.nopub(raw)
        kb = {vr.ident_key(raw): {"判定": "合成疑い", "詳細": "存在しない", "確認日": "2026-11-16", "確認URL": ""}}
        res = vr.judge_ref(r, pub, vr.Ledger([self.row(raw)]), kb)
        self.assertEqual(res["verdict"], vr.V_SYNTH)

    def test_real_ledger_file_valid(self):
        self.assertFalse(LEDGER.warnings, LEDGER.warnings)
        self.assertGreater(len(LEDGER.rows), 0)
        for row in LEDGER.rows:
            with self.subTest(row["ID"]):
                self.assertEqual(row["同定キー"], vr.ident_key(row["記事の表記"]))
                self.assertTrue(row["確認URL"].startswith("http"))


class T07_WholeBookClassification(unittest.TestCase):
    """書籍全体の引用と、章を名指しする参照の判別。曖昧なものは章あり（厳しい側）に倒す。"""

    WHOLE = [
        BOOK_WHOLE,
        "Gelatt KN. Veterinary Ophthalmology. 6th ed. Wiley-Blackwell; 2021.",
        "Duke-Novakovski T et al, eds. BSAVA Manual of Canine and Feline Anaesthesia and Analgesia , 3rd ed. BSAVA, 2016.",
        "Tilley LP. Essentials of Canine and Feline Electrocardiography: Interpretation and Treatment. 3rd ed. Lea & Febiger; 1992.",
        "DiBartola SP, ed. Fluid, Electrolyte, and Acid-Base Disorders in Small Animal Practice. 4th ed. St. Louis: Elsevier Saunders; 2012.",
        "Landsberg GM, et al. Behavior Problems of the Dog and Cat, 3rd ed. Saunders, 2013.",
        "Gorrel C. Veterinary Dentistry for the General Practitioner, 2nd ed. Saunders/Elsevier, 2013.",
    ]
    NOT_WHOLE = {
        "In: で章を名指し": BOOK_CHAPTER_OK,
        "章題が書名の前にある（In: なし）": "Silverstein DC, Hopper K. Trauma. Small Animal Critical Care Medicine. 3rd ed. Elsevier, 2023.",
        "Chapter: 表記": "Gelatt KN et al. Veterinary Ophthalmology, 6th ed. Wiley-Blackwell , 2021. Chapter: Diseases and Surgery of the Canine Cornea.",
        "括弧の章番号": "Silverstein DC, Hopper K. Small Animal Critical Care Medicine , 3rd ed. Elsevier; 2022. (Chapter 63-65)",
        "BSAVA 合成（Chapter:）": "BSAVA Manual of Canine and Feline Anaesthesia and Analgesia, 3rd ed. Chapter: Anaesthesia for specific breeds and conditions. 2016.",
        "薬剤モノグラフ名": "Plumb DC. Phenobarbital / Potassium Bromide / Levetiracetam / Zonisamide. Plumb's Veterinary Drug Handbook 9th ed, 2018.",
        "年:頁": "Silverstein DC, Hopper K, eds. Small Animal Critical Care Medicine. 3rd ed. Elsevier; 2023:373-380.",
        "末尾に注記（曖昧）": "Feldman EC, Nelson RW, Reusch CE, et al. Canine and Feline Endocrinology. 4th ed. Saunders Elsevier. 2015. (インスリノーマ診断と内科・外科管理のゴールドスタンダード)",
        "pp 表記": "Ettinger SJ, Feldman EC. Textbook of Veterinary Internal Medicine, 8th ed. Elsevier, 2017, pp 1176-1200.",
        "書名の後ろに章名らしき語": "Ettinger SJ, Feldman EC. Textbook of Veterinary Internal Medicine, 8th ed. Cardiac Arrhythmias. Elsevier, 2017.",
    }

    def test_whole(self):
        for raw in self.WHOLE:
            with self.subTest(raw[:50]):
                self.assertTrue(vr.whole_book_title(mkref(raw)), raw)

    def test_not_whole(self):
        for name, raw in self.NOT_WHOLE.items():
            with self.subTest(name):
                self.assertEqual(vr.whole_book_title(mkref(raw)), "", raw)

    def test_synth_chapters_never_whole(self):
        for name, raw in SYNTH_SLIPPED.items():
            with self.subTest(name):
                self.assertEqual(vr.whole_book_title(mkref(raw)), "")


class T08_ChangedOnlyMode(unittest.TestCase):
    """変更した参照だけ止めるモード: 番号の振り直し・空白/記号の差は変更なし、書誌の1語でも違えば変更。"""

    BAD = SYNTH_SLIPPED["外傷[1] SACCMに無い章"]

    def write(self, d, name, refs):
        p = Path(d) / name
        p.write_text("# t\n\n## 参照論文\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(refs, 1)) + "\n",
                     encoding="utf-8")
        return p

    def run_main(self, args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = vr.main(args)
        return code, buf.getvalue()

    def test_signature(self):
        a = "Jackson BL, Adin DB. Effect of atenolol in cats. J Vet Cardiol 2015;17 Suppl 1:S296-S305."
        self.assertEqual(vr.ref_signature(a), vr.ref_signature(a.replace(", ", ",  ").replace(".", " .")))
        self.assertEqual(vr.ref_signature(a), vr.ref_signature(a.replace("–", "-")))
        self.assertNotEqual(vr.ref_signature(a), vr.ref_signature(a.replace("atenolol", "propranolol")))
        self.assertNotEqual(vr.ref_signature(a), vr.ref_signature(a.replace("S305", "S306")))
        self.assertNotEqual(vr.ref_signature(a), vr.ref_signature(a.replace("Effect of", "Effects of")))

    def test_renumber_and_whitespace_are_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            base = self.write(d, "base.md", [FP_STAR, self.BAD])
            cur = self.write(d, "cur.md", [self.BAD.replace(", ", " , "), "  " + FP_STAR])   # 順番入れ替え・空白
            code, out = self.run_main([str(cur), "--changed-only", "--base", str(base), "--known-bad", ""])
            self.assertEqual(code, 0, out)
            self.assertIn("既存の不合格（未対応）: 1件", out)
            self.assertNotIn("✅ 全件合格", out)                   # 既存の不合格が残る限り全件合格と言わない
            self.assertIn("全件合格ではない", out)
            self.assertIn("既存記事の部分訂正専用", out.splitlines()[0])   # モード名と使ってよい場面が先頭に出る

    def test_one_word_change_is_changed_and_fails(self):
        with tempfile.TemporaryDirectory() as d:
            base = self.write(d, "base.md", [FP_STAR, self.BAD.replace("Trauma", "Shock")])
            cur = self.write(d, "cur.md", [FP_STAR, self.BAD])
            code, out = self.run_main([str(cur), "--changed-only", "--base", str(base), "--known-bad", ""])
            self.assertEqual(code, 1, out)
            self.assertIn("追加・変更された参照: 1件 / うち不合格 1件", out)

    def test_all_clean_says_all_pass(self):
        with tempfile.TemporaryDirectory() as d:
            base = self.write(d, "base.md", [self.BAD])
            cur = self.write(d, "cur.md", [FP_STAR])
            code, out = self.run_main([str(cur), "--changed-only", "--base", str(base), "--known-bad", ""])
            self.assertEqual(code, 0, out)
            self.assertIn("✅ 全件合格", out)

    def test_strict_mode_still_fails_existing(self):
        with tempfile.TemporaryDirectory() as d:
            cur = self.write(d, "cur.md", [FP_STAR, self.BAD])
            code, out = self.run_main([str(cur), "--known-bad", ""])
            self.assertEqual(code, 1, out)
            self.assertIn("【モード】厳格", out.splitlines()[0])

    def test_base_requires_changed_only_and_single_target(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.write(d, "a.md", [FP_STAR])
            b = self.write(d, "b.md", [FP_STAR])
            self.assertEqual(self.run_main([str(a), "--base", str(b)])[0], 2)
            self.assertEqual(self.run_main([str(a), str(b), "--changed-only", "--base", str(b)])[0], 2)
            self.assertEqual(self.run_main([str(a), "--changed-only"])[0], 2)   # リポジトリ外で基準なし


class T06_RunAndOutput(unittest.TestCase):
    """終了コード・cp932 コンソール・stdout=None の子プロセスでも落ちない。"""

    def write_md(self, d, refs):
        p = Path(d) / "テスト記事①.md"
        body = "# テスト①🐶\n\n## 参照論文\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(refs, 1)) + "\n"
        p.write_text(body, encoding="utf-8")
        return p

    def run_main(self, args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = vr.main(args)
        return code, buf.getvalue()

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ok = self.write_md(d, [FP_STAR])
            code, out = self.run_main([str(ok), "--known-bad", ""])
            self.assertEqual(code, 0, out)
            bad = self.write_md(d, [FP_STAR, SYNTH_SLIPPED["外傷[1] SACCMに無い章"]])
            code, out = self.run_main([str(bad), "--known-bad", ""])
            self.assertEqual(code, 1, out)
            self.assertIn("次の一手", out)
            self.assertIn("台帳で合格した文献", out)
            self.assertIn("PubMed照合不能で台帳に無い", out)

    def test_no_targets_is_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(vr.main([]), 2)

    def test_csv_columns_compatible(self):
        old_cols = ["file", "ref_no", "verdict", "authors", "title", "bib", "pmid", "evidence", "note", "raw"]
        self.assertEqual(vr.CSV_FIELDS[:10], old_cols)

    def test_cp932_console_subprocess(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write_md(d, ["Müller Ä, Smith B. Ünusual ① case 🐱. Tierärztl Prax 2014;42(4):231-239.",
                                  BOOK_WHOLE])
            env = dict(os.environ, PYTHONIOENCODING="cp932", PYTHONUTF8="0")
            cp = subprocess.run([sys.executable, str(MODULE_PATH), str(p), "--dry-run"],
                                capture_output=True, env=env, timeout=120)
            self.assertEqual(cp.returncode, 0, cp.stderr.decode("utf-8", "replace"))
            self.assertNotIn(b"Traceback", cp.stderr)

    def test_stdout_none_child(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write_md(d, ["Müller Ä. Ünusual ① case 🐱. 2024.", BOOK_WHOLE])
            code = ("import sys, runpy; sys.stdout=None; sys.stderr=None; "
                    f"sys.argv=[{str(MODULE_PATH)!r}, {str(p)!r}, '--dry-run']\n"
                    "try:\n    runpy.run_path(sys.argv[0], run_name='__main__')\n"
                    "except SystemExit as e:\n    open(r'" + str(Path(d) / 'rc.txt') + "','w').write(str(e.code))\n")
            cp = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=120)
            self.assertEqual(cp.returncode, 0, cp.stderr.decode("utf-8", "replace"))
            self.assertEqual((Path(d) / "rc.txt").read_text(), "0")

    def test_stdout_none_in_process_with_failures(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write_md(d, [SYNTH_SLIPPED["外傷[1] SACCMに無い章"], FP_UMLAUT])
            so, se = sys.stdout, sys.stderr
            try:
                sys.stdout, sys.stderr = None, None
                code = vr.main([str(p), "--known-bad", ""])
            finally:
                sys.stdout, sys.stderr = so, se
            self.assertEqual(code, 1)


if __name__ == "__main__":
    try:
        result = unittest.main(exit=False, verbosity=2).result
    finally:
        REPLAY.save()
        if REPLAY.missing:
            print(f"\n保存済みの応答が無かったURL: {len(REPLAY.missing)}件（VR_RECORD=1 で取り直す）", file=sys.stderr)
    sys.exit(0 if result.wasSuccessful() else 1)

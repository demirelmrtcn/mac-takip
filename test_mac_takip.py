"""Maç takibi sınaması (ağ yok). Çalıştır: venv\\Scripts\\python test_mac_takip.py"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

import mac_takip as t

BAS = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)


def olay(state, ad, dk="0'", ev="0", dep="0", goller=(), takim="1895"):
    return {"id": "1", "date": "2026-11-30T18:00Z", "status": {"displayClock": dk, "type": {
        "state": state, "name": ad, "completed": state == "post" and ad == "STATUS_FULL_TIME"}},
        "competitions": [{"competitors": [
            {"homeAway": "home", "score": ev, "team": {"id": takim, "displayName": "Besiktas"}},
            {"homeAway": "away", "score": dep, "team": {"id": "432", "displayName": "Galatasaray"}}],
            "details": [{"clock": {"displayValue": d}, "team": {"id": "1895"}, "scoringPlay": True,
                         "athletesInvolved": [{"displayName": k}]} for d, k in goller]}]}


assert t.mac(olay("pre", "STATUS_SCHEDULED", takim="9"), "tur.1") is None
PRE, ORTA = olay("pre", "STATUS_SCHEDULED"), olay("in", "STATUS_SECOND_HALF", "63'", "1", "0", [("12'", "A")])
SON = olay("post", "STATUS_FULL_TIME", "90'", "1", "0", [("12'", "A")])


def kos(akis, basla, dosya, bozuk_telegram=0, kacan=()):
    """akis: [(dakika, olay)] maç başından itibaren; sahte saat uyu() ile ilerler."""
    saat, giden, kalan = [basla], [], [bozuk_telegram]

    def getir(url):
        if "/summary" in url:
            return {"keyEvents": list(kacan) if (saat[0] - BAS).total_seconds() > 4000 else []}
        if "/tur.1/" not in url or "20261130" not in url:
            return {"events": []}
        dk = (saat[0] - BAS).total_seconds() / 60
        o = next((o for d, o in reversed(akis) if dk >= d), akis[0][1])
        if o is None:
            raise OSError("yok")
        return {"events": [o]}

    def gonder(m):
        if kalan[0]:
            kalan[0] -= 1
            return False
        giden.append(m)
        return True
    t.takip(dosya, gonder, getir, lambda: saat[0], lambda s: saat.__setitem__(0, saat[0] + timedelta(seconds=s)))
    return giden


with tempfile.TemporaryDirectory() as k:
    def d(ad):
        return os.path.join(k, ad)
    tam = [(-999, PRE), (1, olay("in", "STATUS_FIRST_HALF", "1'")), (12, ORTA), (110, SON)]
    g = kos(tam, BAS - timedelta(hours=2), d("a"))
    assert len(g) == 3 and g[0].startswith("Maç başladı: Beşiktaş – Galatasaray") and g[1].startswith("Gol! Beşiktaş 1 – 0"), g
    assert "A 12'" in g[1] and g[2].startswith("Maç bitti: Beşiktaş 1 – 0 Galatasaray"), g
    assert kos(tam, BAS + timedelta(minutes=120), d("a")) == []              # ikinci çalıştırma tekrar göndermez
    assert kos(tam, BAS - timedelta(hours=5), d("b")) == []                  # maç uzakta: hemen çıkar
    g = kos(tam, BAS + timedelta(minutes=60), d("c"))                        # ortadan başlama
    assert len(g) == 2 and g[0].startswith("Maç sürüyor (63'): Beşiktaş 1 – 0"), g
    assert len(kos(tam, BAS, d("e"), bozuk_telegram=1)) == 3                 # gönderilemeyen mesaj yeniden denenir
    g = kos(tam[:2] + [(5, None)] + tam[2:], BAS, d("f"))                    # kaynak geçici bozulursa sürer
    assert len(g) == 3, g
    sifir = olay("in", "STATUS_FIRST_HALF", "20'")                           # gol, iptal, yeniden gol
    g = kos(tam[:2] + [(12, ORTA), (20, sifir), (30, ORTA), (110, SON)], BAS, d("h"))
    assert [x.split(" ")[0] for x in g] == ["Maç", "Gol!", "Gol", "Gol!", "Maç"] and "iptal" in g[2], g
    kirmizi = olay("in", "STATUS_SECOND_HALF", "70'")
    kirmizi["competitions"][0]["details"] = [{"clock": {"displayValue": "70'"}, "team": {"id": "432"}, "redCard": True,
                                              "athletesInvolved": [{"displayName": "K"}]}]
    pen = [{"type": {"type": x}, "clock": {"displayValue": "75'"}, "period": {"number": p}, "team": {"displayName": "Besiktas"},
            "participants": [{"athlete": {"displayName": "P"}}]} for x, p in
           (("penalty---missed", 2), ("penalty---saved", 2), ("penalty---missed", 5))]
    g = kos([(-999, PRE), (1, sifir), (70, kirmizi), (110, olay("post", "STATUS_FULL_TIME"))], BAS, d("j"), kacan=pen)
    assert [x.split(":")[0] for x in g][1:] in (["Kırmızı kart", "Penaltı kaçtı", "Maç bitti"],
                                                ["Penaltı kaçtı", "Kırmızı kart", "Maç bitti"]), g
    assert "P (Beşiktaş) 75'" in " ".join(g) and "K (Galatasaray) 70'" in " ".join(g), g
    g = kos([(-999, olay("post", "STATUS_POSTPONED"))], BAS + timedelta(minutes=1), d("i"))
    assert len(g) == 1 and "ertelendi" in g[0], g

# kaçan penaltı: Süper Lig'de çift kayıt (atan + kaleci), Avrupa'da yalnız "saved" (atan)
def pn(tur, takim, dk="54'", p=2):
    return {"type": {"type": tur}, "clock": {"displayValue": dk}, "period": {"number": p}, "team": {"displayName": takim}}


cift = {"keyEvents": [pn("penalty---missed", "A"), pn("penalty---saved", "B")]}
assert [o["team"]["displayName"] for o in t.kacanlar(cift, "tur.1")] == ["A"] == \
    [o["team"]["displayName"] for o in t.kacanlar(cift, "uefa.europa")]
assert len(t.kacanlar({"keyEvents": [pn("penalty---saved", "Besiktas")]}, "uefa.europa")) == 1
assert not t.kacanlar({"keyEvents": [pn("penalty---saved", "B")]}, "tur.1")
assert not t.kacanlar({"keyEvents": [pn("penalty---saved", "B", "120'", 5)]}, "uefa.europa")

# gece yarısını aşan maç ve hata/maç yok ayrımı
try:
    t.maclar(BAS, lambda u: (_ for _ in ()).throw(OSError()))
    raise AssertionError("okunamayınca hata vermeli")
except OSError:
    pass
assert t.simdi_mac([t.mac(ORTA, "tur.1")], BAS + timedelta(hours=7))["durum"] == "in"
assert t.simdi_mac([t.mac(SON, "tur.1")], BAS + timedelta(hours=5)) is None
print("tamam: maç takibi")

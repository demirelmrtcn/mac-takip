"""Beşiktaş maçlarının canlı durumu (ESPN açık akışı) ve bulut bildirimi.

Yalnız standart kütüphane: uygulama içe aktarır, GitHub Actions doğrudan çalıştırır:
    python mac_takip.py <durum.json> [--deneme]
Uygulama maçın ortasında açılsa bile `simdi()` tüm skoru ve olayları verir; geçmişi ESPN tutar.
Türkiye Kupası ve Süper Kupa ESPN'de yok, bu maçlar bulunmaz.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

TAKIM = "1895"
TABAN = "https://site.api.espn.com/apis/site/v2/sports/soccer"
LIGLER = {"tur.1": "Süper Lig", "uefa.champions": "Şampiyonlar Ligi", "uefa.champions_qual": "Şampiyonlar Ligi elemesi",
          "uefa.europa": "Avrupa Ligi", "uefa.europa_qual": "Avrupa Ligi elemesi", "uefa.europa.conf": "Konferans Ligi",
          "uefa.europa.conf_qual": "Konferans Ligi elemesi", "uefa.super_cup": "UEFA Süper Kupa",
          "club.friendly": "Hazırlık maçı"}
ADLAR = {"Besiktas": "Beşiktaş", "Fenerbahce": "Fenerbahçe", "Goztepe": "Göztepe", "Istanbul Basaksehir": "Başakşehir"}
OYNANMADI = {"STATUS_POSTPONED": "ertelendi", "STATUS_CANCELED": "iptal edildi", "STATUS_ABANDONED": "yarıda kaldı",
             "STATUS_SUSPENDED": "durduruldu", "STATUS_DELAYED": "gecikti"}
BEKLEME = timedelta(hours=3)  # GitHub zamanlaması saatlerce gecikebilir: maça bu kadar kala iş başlar ve bekler


def al(url, deneme=3):
    for i in range(deneme):
        try:
            istek = urllib.request.Request(url, headers={"User-Agent": "mac-takip"})
            with urllib.request.urlopen(istek, timeout=15) as r:
                return json.load(r)
        except (OSError, ValueError):
            if i == deneme - 1:
                raise
            time.sleep(2 * (i + 1))


def mac(olay, lig):
    """ESPN olayı → sade kayıt; Beşiktaş maçı değilse None."""
    c = olay["competitions"][0]
    taraf = {x["homeAway"]: x for x in c["competitors"]}
    if TAKIM not in (x["team"]["id"] for x in c["competitors"]):
        return None
    ad = {t: ADLAR.get(x["team"]["displayName"], x["team"]["displayName"]) for t, x in taraf.items()}
    kimin = {x["team"]["id"]: ad[t] for t, x in taraf.items()}
    d = olay.get("status") or c["status"]
    olaylar = []
    for o in c.get("details") or []:
        if o.get("shootout") or not (o.get("scoringPlay") or o.get("redCard")):
            continue
        kisi = (o.get("athletesInvolved") or [{}])[0].get("displayName", "")
        olaylar.append({"dk": o["clock"]["displayValue"], "takim": kimin.get(o["team"]["id"], ""), "kisi": kisi,
                        "tur": "kırmızı kart" if o.get("redCard") else "kendi kalesine" if o.get("ownGoal")
                        else "penaltı golü" if o.get("penaltyKick") else "gol"})
    return {"id": olay["id"], "kod": lig, "lig": LIGLER.get(lig, lig), "baslar": olay["date"].replace("Z", "+00:00"),
            "durum": d["type"]["state"], "ad": d["type"]["name"], "bitti": bool(d["type"].get("completed")),
            "dakika": d.get("displayClock", ""), "ev": ad["home"], "dep": ad["away"],
            "ev_gol": taraf["home"].get("score"), "dep_gol": taraf["away"].get("score"),
            "penalti": [taraf["home"].get("shootoutScore"), taraf["away"].get("shootoutScore")], "olaylar": olaylar}


def maclar(simdi, getir=al, ligler=tuple(LIGLER)):
    """Dün, bugün ve yarının Beşiktaş maçları. Gece yarısını aşan maç kaybolmasın diye üç gün sorulur."""
    isler = [(lig, (simdi + timedelta(days=g)).strftime("%Y%m%d")) for lig in ligler for g in (-1, 0, 1)]

    def cek(lg):
        try:
            return [mac(o, lg[0]) for o in getir(f"{TABAN}/{lg[0]}/scoreboard?dates={lg[1]}").get("events", [])]
        except (OSError, ValueError):
            return None
    with ThreadPoolExecutor(6) as h:
        sonuc = list(h.map(cek, isler))
    # ilk lig (Süper Lig ya da izlenen maçın ligi) okunamadıysa "maç yok" demek yanlış olur
    if any(s is None for s, i in zip(sonuc, isler) if i[0] == ligler[0]):
        raise OSError("ESPN okunamadı")
    hepsi = {m["id"]: m for s in sonuc if s for m in s if m}
    return sorted(hepsi.values(), key=lambda m: m["baslar"])


def simdi_mac(liste, simdi):
    """Şu an gösterilecek maç: oynanan; yoksa 3 saat içinde başlayacak; yoksa son 4 saatte başlamış biten."""
    def fark(m):
        return datetime.fromisoformat(m["baslar"]) - simdi
    return (next((m for m in liste if m["durum"] == "in"), None)
            or next((m for m in liste if m["durum"] == "pre" and -timedelta(hours=1) < fark(m) <= BEKLEME), None)
            or next((m for m in liste if m["durum"] == "post" and -timedelta(hours=4) < fark(m) <= timedelta(0)), None))


def skor(m):
    s = f"{m['ev']} {m['ev_gol']} – {m['dep_gol']} {m['dep']}"
    p = m["penalti"]
    return s + (f" (pen. {p[0]}–{p[1]})" if None not in p else "")


def kacanlar(ozet, kod):
    """Özet akışındaki kaçan penaltı olayları (seri penaltılar hariç). Süper Lig'de atan 'missed', kaleci 'saved' diye
    iki kayıt gelir; Avrupa'da yalnız 'saved' vardır ve atan oyuncuyu gösterir."""
    o_ = [o for o in ozet.get("keyEvents") or [] if o.get("team") and (o.get("period") or {}).get("number", 1) < 5]
    kacti = [o for o in o_ if o["type"].get("type") == "penalty---missed"]
    if kod != "tur.1":
        anlar = {o["clock"]["displayValue"] for o in kacti}
        kacti += [o for o in o_ if o["type"].get("type") == "penalty---saved" and o["clock"]["displayValue"] not in anlar]
    return kacti


def kacan_penaltilar(m, getir=al):
    """[(dakika, takım, kişi)]; skor akışında olmadığı için özetten okunur."""
    s = getir(f"{TABAN}/{m['kod']}/summary?event={m['id']}")
    return [(o["clock"]["displayValue"], takim_adi(o["team"]), kisi(o)) for o in kacanlar(s, m["kod"])]


def takim_adi(t):
    return ADLAR.get(t["displayName"], t["displayName"])


def kisi(o):
    return ((o.get("participants") or [{}])[0].get("athlete") or {}).get("displayName", "")


def mesajlar(m, gonderilen, kacan=()):
    """[(anahtar, metin)]. Aynı anahtar ikinci kez üretilmez; metin None ise sessizce gönderilmiş sayılır.
    '-' ile başlayan anahtar, iptal edilen golün kaydını siler. Sayıma dayanır: ESPN dakika/isim düzeltince tekrar gitmez."""
    k, cikti = m["id"], []

    def ekle(ad, metin):
        if f"{k}:{ad}" not in gonderilen:
            cikti.append((f"{k}:{ad}", metin))
    if m["ad"] in OYNANMADI:
        ekle(m["ad"], f"Maç {OYNANMADI[m['ad']]}: {m['ev']} – {m['dep']} ({m['lig']})")
    if m["durum"] == "pre" or (m["durum"] == "post" and not m["bitti"]):
        return cikti
    yeni = f"{k}:basladi" not in gonderilen
    goller = [o for o in m["olaylar"] if o["tur"] != "kırmızı kart"]
    if yeni and m["durum"] == "in":
        ilk = m["dakika"] in ("", "0'", "1'", "2'", "3'", "4'", "5'") and not m["olaylar"]
        ekle("basladi", f"Maç başladı: {m['ev']} – {m['dep']} ({m['lig']})" if ilk
             else f"Maç sürüyor ({m['dakika']}): {skor(m)} ({m['lig']})")
    sessiz = yeni  # ortadan başlandıysa eski olaylar tek tek gönderilmez, skor zaten yazıldı
    ev, dep = int(m["ev_gol"] or 0), int(m["dep_gol"] or 0)
    for taraf, n in (("ev", ev), ("dep", dep)):
        for i in range(1, n + 1):
            son = goller[-1] if len(goller) == ev + dep and goller else None
            ekle(f"gol:{taraf}:{i}", None if sessiz else f"Gol! {skor(m)} ({m['dakika']})"
                 + (f"\n{son['kisi']} {son['dk']}" + ("" if son["tur"] == "gol" else f" · {son['tur']}") if son else ""))
        for a in sorted(gonderilen):
            if a.startswith(f"{k}:gol:{taraf}:") and int(a.rsplit(":", 1)[1]) > n:
                cikti.append((f"-{a}", f"Gol iptal, skor düzeltildi: {skor(m)} ({m['dakika']})"))
    for i, o in enumerate((o for o in m["olaylar"] if o["tur"] == "kırmızı kart"), 1):
        ekle(f"kirmizi:{i}", None if sessiz else f"Kırmızı kart: {o['kisi']} ({o['takim']}) {o['dk']} · {skor(m)}")
    for i, (dk, takim, kisi) in enumerate(kacan, 1):
        ekle(f"kacan:{i}", None if sessiz else f"Penaltı kaçtı: {kisi} ({takim}) {dk} · {skor(m)}")
    if m["ad"] == "STATUS_SHOOTOUT":
        ekle("seri", f"Maç penaltılara kaldı: {skor(m)}")
    if m["durum"] == "post":
        golcu = ", ".join(f"{o['kisi']} {o['dk']}" for o in goller)
        ekle("bitti", f"Maç bitti: {skor(m)} ({m['lig']})" + (f"\nGoller: {golcu}" if golcu else ""))
    return cikti


def telegram(metin):
    veri = urllib.parse.urlencode({"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": metin}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage", veri,
                                    timeout=20) as r:
            return json.load(r).get("ok")
    except OSError as e:  # adres anahtarı içerir: hata metni aynen yazılmaz
        print("telegram gönderilemedi:", type(e).__name__, getattr(e, "code", ""))
        return False


def takip(dosya, gonder=telegram, getir=al, saat=lambda: datetime.now(timezone.utc), uyu=time.sleep,
          sure=timedelta(hours=5, minutes=20)):
    """Maç yoksa hemen çıkar; varsa bitene kadar izler. `dosya`: gönderilenler (çalıştırmalar arasında saklanır)."""
    try:
        with open(dosya, encoding="utf-8") as f:
            gonderilen = set(json.load(f))
    except (OSError, ValueError):
        gonderilen = set()
    son, ligler = saat() + sure, tuple(LIGLER)
    while saat() < son:
        try:
            m = simdi_mac(maclar(saat(), getir, ligler), saat())
        except OSError as e:
            print("kaynak:", e)
            uyu(60)
            continue
        if not m:
            print("yakında maç yok")
            return
        ligler = (m["kod"],)
        kacan = ()
        if m["durum"] == "in":
            try:
                kacan = kacan_penaltilar(m, getir)
            except (OSError, ValueError, KeyError) as e:
                print("özet:", type(e).__name__)
        for anahtar, metin in mesajlar(m, gonderilen, kacan):
            if metin is None or gonder(metin):
                if anahtar[0] == "-":
                    gonderilen.discard(anahtar[1:])
                else:
                    gonderilen.add(anahtar)
                with open(dosya, "w", encoding="utf-8") as f:
                    json.dump(sorted(gonderilen)[-400:], f)
                print("gönderildi:", anahtar)
        if m["durum"] == "post" and not mesajlar(m, gonderilen):
            return
        kalan = (datetime.fromisoformat(m["baslar"]) - saat()).total_seconds()
        uyu(min(max(kalan, 60), 900) if m["durum"] == "pre" else 60)


if __name__ == "__main__":
    if "--deneme" in sys.argv:
        for m in maclar(datetime.now(timezone.utc)):
            print(m["baslar"], m["durum"], skor(m), m["lig"])
        sys.exit(0 if telegram("Maç takibi deneme mesajı") else 1)
    takip(sys.argv[1])

import argparse
import sys

from collector import aktarma, eshot
from collector.firestore import Yukleyici
from collector.http import hata_metni


def dk(sn: int) -> str:
    return f"{round(sn / 60)} dk"


def yazdir(n: int, s: dict) -> None:
    b = s["bacaklar"]
    baslik = " → ".join(x["hat"] for x in b)
    print(f"{n}. {baslik}: toplam {dk(s['toplam_sn'])}")
    for i, x in enumerate(b):
        print(f"   {x['hat']} ({x['ad']}): {x['binis']['ad']} → {x['inis']['ad']}, {x['durak']} durak, {dk(x['sure_sn'])}")
        if i == 0 and len(b) > 1:
            kaynak = "canlı" if s["bekleme_canli"] else "tahmini"
            print(f"   aktarma: {s['yurume_m']} m yürüme, bekleme {dk(s['bekleme_sn'])} ({kaynak})")


def main() -> int:
    p = argparse.ArgumentParser(description="Son ölçümlere göre doğrudan ve tek aktarmalı otobüs seçenekleri")
    p.add_argument("binis", help="Durak adı (parçası) veya durak ID")
    p.add_argument("inis", help="Durak adı (parçası) veya durak ID")
    p.add_argument("--canli", action="store_true", help="Aktarma beklemesini ESHOT canlı verisinden hesapla")
    p.add_argument("--yurume", type=int, default=aktarma.MAKS_YURUME_M, help="Aktarmada en fazla yürüme (m)")
    a = p.parse_args()

    kayitlar = [k for k in Yukleyici({}).son_hepsi_oku() if k.get("duraklar")]
    if not kayitlar:
        print("Durak süreli ölçüm yok (yeni toplayıcının ilk turunu bekleyin)")
        return 1
    secenekler = aktarma.secenekler(kayitlar, a.binis, a.inis, a.yurume)
    if not secenekler:
        print(f"'{a.binis}' → '{a.inis}' için takip edilen hatlarda doğrudan ya da tek aktarmalı yol bulunamadı")
        return 1
    if a.canli:
        onbellek = {}
        for i, s in enumerate(secenekler):
            if len(s["bacaklar"]) != 2:
                continue
            durak_id = s["bacaklar"][1]["binis"]["id"]
            if durak_id not in onbellek:
                try:
                    onbellek[durak_id] = eshot.durak_yaklasanlar(int(durak_id))[0]
                except Exception as e:
                    print(f"(ESHOT canlı veri alınamadı, durak {durak_id}: {hata_metni(e)})")
                    onbellek[durak_id] = []
            secenekler[i] = aktarma.canli_uygula(s, kayitlar, onbellek[durak_id])
        secenekler.sort(key=lambda s: s["toplam_sn"])
    print(f"Ölçüm: {kayitlar[0]['ts'][11:16]} civarı\n")
    for n, s in enumerate(secenekler, 1):
        yazdir(n, s)
    return 0


if __name__ == "__main__":
    sys.exit(main())

import argparse
import sys

from collector import otobus
from collector.firestore import Yukleyici


def dk(sn: int) -> str:
    return f"{round(sn / 60)} dk"


def main() -> int:
    p = argparse.ArgumentParser(description="Son ölçüme göre iki durak arası otobüs süresi")
    p.add_argument("hat")
    p.add_argument("binis", help="Durak adı (parçası) veya durak ID")
    p.add_argument("inis", help="Durak adı (parçası) veya durak ID")
    a = p.parse_args()

    kayitlar = Yukleyici({}).son_hat_oku(a.hat)
    if not kayitlar:
        print(f"{a.hat} için durak süreli ölçüm yok (yeni toplayıcının ilk turunu bekleyin)")
        return 1
    sonuclar = []
    for k in kayitlar:
        ilk = otobus.durak_arasi(k, a.binis, a.inis)
        if not ilk:
            continue
        bas = next(i for i, d in enumerate(k["duraklar"]) if d["id"] == ilk["binis"]["id"])
        in_mi = otobus.eslestirici([k], a.inis)
        for d in k["duraklar"][bas + 1:]:
            if in_mi(d):
                sonuclar.append(otobus.durak_arasi(k, ilk["binis"]["id"], d["id"]))
    if not sonuclar:
        for k in kayitlar:
            print(f"{k['ad']}: " + ", ".join(d["ad"] for d in k["duraklar"]))
        print(f"\n'{a.binis}' → '{a.inis}' sırası iki yönde de bulunamadı; yukarıdaki durak adlarından birini yazın")
        return 1
    for r in sonuclar:
        print(f"{r['hat']} {r['ad']} (ölçüm {r['ts'][11:16]})")
        print(f"  {r['binis']['ad']} → {r['inis']['ad']}: {r['durak']} durak, {r['mesafe_m'] / 1000:.1f} km")
        print(f"  şu an {dk(r['su_an_sn'])} | normalde {dk(r['normal_sn'])} | trafiksiz {dk(r['trafiksiz_sn'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

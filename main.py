import logging
import queue
import sys
from logging.handlers import RotatingFileHandler

from collector import config as C


def log_kur() -> queue.Queue:
    C.klasorleri_olustur()
    bicim = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    kok = logging.getLogger("toplayici")
    kok.setLevel(logging.INFO)
    dosya = RotatingFileHandler(C.LOGS / "toplayici.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    dosya.setFormatter(bicim)
    kok.addHandler(dosya)

    from gui.app import KuyrukHandler
    q: queue.Queue = queue.Queue()
    ekran = KuyrukHandler(q)
    ekran.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    kok.addHandler(ekran)
    return q


def main():
    q = log_kur()
    from gui.app import Uygulama
    uygulama = Uygulama(q)
    logging.getLogger("toplayici").info("Uygulama açıldı. Toplamaya başlamak için Başlat'a basın.")
    uygulama.mainloop()


if __name__ == "__main__":
    sys.exit(main())

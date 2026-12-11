YONLER = ("git", "don")


def yer(cfg: dict, yer_id: str) -> dict:
    return next(y for y in cfg["yerler"] if y["id"] == yer_id)


def _nokta(d: dict) -> dict:
    return {"enlem": d["enlem"], "boylam": d["boylam"]}


def araba_rotalari(cfg: dict) -> list[dict]:
    ev = _nokta(cfg["konumlar"]["ev"])
    rotalar = []
    for y in cfg["yerler"]:
        if not y.get("araba", True):
            continue
        for yon in YONLER:
            a, b = (ev, _nokta(y)) if yon == "git" else (_nokta(y), ev)
            rotalar.append({"id": f"{y['id']}_{yon}", "hedef": y["id"], "yon": yon, "a": a, "b": b})
    return rotalar

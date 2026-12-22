"""Kiểm thử theo dõi giá: chịu lỗi từng mã, đếm lỗi bền, báo mất nguồn/phục hồi đúng một lần."""
from __future__ import annotations

import json
from datetime import datetime

from zstock import danh_muc, notify, theo_doi
from zstock.data_ssi import NGUON_SSI, ProviderError


def _doc_outbox() -> list[dict]:
    p = notify.discord_outbox_path()
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_loi_mot_ma_khong_chan_ma_khac(monkeypatch):
    danh_muc.dat_canh_bao("FPT", "tren", 1)
    danh_muc.dat_canh_bao("HPG", "tren", 1)

    class MixedProv:
        nguon = NGUON_SSI

        def gia_hien_tai(self, ma: str) -> dict:
            if ma == "FPT":
                raise ProviderError("Cả hai nguồn giá đều lỗi cho FPT")
            return {"ma": ma, "ngay": "2026-12-21", "gia": 19_350.0, "nguon": NGUON_SSI}

    monkeypatch.setattr(theo_doi, "get_provider", lambda: MixedProv())
    now = datetime(2026, 12, 21, 10, 0)
    res = theo_doi.chay(now)
    assert res["da_chay"] is True
    assert res["loi_ma"] == 1
    assert res["da_bao"] == 1
    assert res["loi_lien_tiep"] == 0
    tin = _doc_outbox()
    assert len(tin) == 1 and tin[0]["tieu_de"].startswith("HPG")


def test_dem_loi_ben_bao_mat_nguon_va_phuc_hoi_mot_lan(monkeypatch):
    danh_muc.dat_canh_bao("FPT", "tren", 1_000_000_000)  # không chạm ngưỡng giá
    now = datetime(2026, 12, 21, 10, 0)

    class DownProv:
        nguon = NGUON_SSI

        def gia_hien_tai(self, ma: str) -> dict:
            raise ProviderError("Cả hai nguồn đều lỗi — SSI & VNDirect")

    class UpProv:
        nguon = NGUON_SSI

        def gia_hien_tai(self, ma: str) -> dict:
            return {"ma": ma, "ngay": "2026-12-21", "gia": 47_050.0, "nguon": NGUON_SSI}

    # Lượt 1 & 2 lỗi: chưa đủ ngưỡng 3, chưa báo
    monkeypatch.setattr(theo_doi, "get_provider", lambda: DownProv())
    r1 = theo_doi.chay(now)
    r2 = theo_doi.chay(now)
    assert r1["loi_lien_tiep"] == 1 and r1["da_bao_mat_nguon"] is False
    assert r2["loi_lien_tiep"] == 2 and r2["da_bao_mat_nguon"] is False
    assert _doc_outbox() == []

    # Lượt 3 lỗi: đủ ngưỡng → gửi ĐÚNG MỘT cảnh báo khẩn
    r3 = theo_doi.chay(now)
    assert r3["loi_lien_tiep"] == 3 and r3["da_bao_mat_nguon"] is True
    tin = _doc_outbox()
    assert len(tin) == 1
    assert tin[0]["gap"] is True
    assert "mất nguồn giá" in tin[0]["tieu_de"]

    # Lượt 4 & 5 vẫn lỗi: trạng thái bền trên đĩa → KHÔNG báo lặp
    r4 = theo_doi.chay(now)
    assert r4["loi_lien_tiep"] == 4 and r4["da_bao_mat_nguon"] is True
    assert len(_doc_outbox()) == 1

    # Phục hồi: gửi ĐÚNG MỘT thông báo phục hồi và đặt lại trạng thái
    monkeypatch.setattr(theo_doi, "get_provider", lambda: UpProv())
    r5 = theo_doi.chay(now)
    assert r5["loi_lien_tiep"] == 0 and r5["da_bao_mat_nguon"] is False
    tin = _doc_outbox()
    assert len(tin) == 2
    assert tin[1]["gap"] is False
    assert "lấy lại được giá" in tin[1]["tieu_de"]

    # Lượt tiếp theo bình thường: KHÔNG báo lặp phục hồi
    theo_doi.chay(now)
    assert len(_doc_outbox()) == 2


def test_ngoai_gio_khong_dem_loi_khong_bao(monkeypatch):
    danh_muc.dat_canh_bao("FPT", "tren", 1)

    class DownProv:
        nguon = NGUON_SSI

        def gia_hien_tai(self, ma: str) -> dict:
            raise ProviderError("lỗi mạng")

    monkeypatch.setattr(theo_doi, "get_provider", lambda: DownProv())
    ngoai_gio = datetime(2026, 12, 21, 16, 0)
    for _ in range(5):
        r = theo_doi.chay(ngoai_gio)
        assert r["da_chay"] is False
    assert _doc_outbox() == []
    assert not theo_doi.state_path().exists()

"""CSV 口径：缺回弹读数可导入、整班五千筐加标注行不超上限、往返解析一致。"""
from shift_data import make_shift

from src.business.profile import PROFILE
from src.utils.csv_data import parse_csv, render_csv

COLUMNS = PROFILE["columns"]
KEYS = [column["key"] for column in COLUMNS]


def test_missing_rebound_parses_as_none():
    header = ",".join(KEYS)
    contents = f"{header}\r\nQL-P01,待处理,12.5,30,,4.2,\r\n"
    rows = parse_csv(contents, COLUMNS)
    assert rows[0]["rebound"] is None
    assert rows[0]["track"] is None


def test_full_shift_with_labels_within_row_cap():
    rows, _, _ = make_shift()
    assert len(rows) == 5315  # 五千待分线筐 + 参考/留出标注筐
    parsed = parse_csv(render_csv(rows, KEYS), COLUMNS)
    assert len(parsed) == len(rows)


def test_render_parse_round_trip():
    rows, _, _ = make_shift(seed=7, n_pending=50)
    parsed = parse_csv(render_csv(rows, KEYS), COLUMNS)
    assert parsed == rows

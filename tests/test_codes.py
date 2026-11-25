import pandas as pd

from rifaccess.codes import normalize_douar_code


def test_normalize_douar_code_handles_floats_and_leading_zeros():
    codes = pd.Series(
        ["510303201001", "1510303201001.0", 1510303201001, " 1510303201002 ", None]
    )
    out = normalize_douar_code(codes)
    assert out.iloc[0] == "0510303201001"
    assert out.iloc[1] == "1510303201001"
    assert out.iloc[2] == "1510303201001"
    assert out.iloc[3] == "1510303201002"
    assert pd.isna(out.iloc[4])

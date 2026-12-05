# Golden DCF fixtures (WT-25)

- `golden-dcf.xlsx` is the hand-built source of truth: five cases (ADBE, AAPL, JNJ, HD, CSCO), one
  sheet each. Filing inputs are typed in blue and each one is cited (us-gaap tag, period, form,
  accession and filed date, in columns C–J and a cell comment). Every calculation is a formula. It
  was built before any valuation code and imports nothing from `glint`.
- `golden-dcf.csv` holds the workbook's evaluated **Summary** sheet. `test_dcf.py` reads it: the
  workbook stores formulas and no cached values, and the engine doesn't depend on openpyxl.

**If you change the workbook, regenerate the CSV.** Use a throwaway environment, outside the
engine's dependencies:

```bash
uv run --no-project --with openpyxl --with pycel python - <<'PY'
import csv
from openpyxl import load_workbook
from pycel import ExcelCompiler
p = "engine/tests/valuation/fixtures/golden-dcf.xlsx"
s, xl = load_workbook(p)["Summary"], ExcelCompiler(filename=p)
heads = [c.value for c in s[2]]
with open(p.replace(".xlsx", ".csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(heads)
    for r in range(3, 8):
        row = [s.cell(r, 1).value]
        for j in range(2, len(heads) + 1):
            v = xl.evaluate(f"'Summary'!{s.cell(r, j).coordinate}")
            row.append(repr(v) if isinstance(v, float) else v)
        w.writerow(row)
PY
```

Excel or LibreOffice give the same numbers to about 1e-12. Educational tool. Not investment advice.

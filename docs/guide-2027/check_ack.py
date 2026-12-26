from pathlib import Path

preview = Path("output/AT24C02_FUNC_BW_preview.txt")
rows = {}
for line in preview.read_text(encoding="utf-8-sig").splitlines():
    f = [t.strip() for t in line.split("|")]
    if f[0].isdigit() and 38 <= int(f[0]) <= 41:
        rows[int(f[0])] = f[:7]

ns = sorted(rows)
if ns != [38, 39, 40, 41] or any(len(rows[n]) < 7 for n in ns):
    raise ValueError("先核对样例版本、向量编号和表头")
print(ns, "".join(rows[n][5] for n in ns), "".join(rows[n][6] for n in ns))

def unexpected(data):
    return [n for n in ns if data[n][5] == "1" and data[n][6] != "L"]

print(unexpected(rows))
bad = {n: r[:] for n, r in rows.items()}
bad[39][6] = "0"  # 只改内存里的副本
print(unexpected(bad))

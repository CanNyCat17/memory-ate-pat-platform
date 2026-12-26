"""单线 SPI NAND 离线练习 | Python 3.8+，仅用标准库。

python 03_离线练习.py                 打印主例
python 03_离线练习.py --demo          换页、换列和漏发 13h
python 03_离线练习.py --csv read.csv  导出主例的一拍一行练习表，只新建
python 03_离线练习.py --check read.csv  独立回读，按手算主例核对
python 03_离线练习.py --self-test     运行回归测试

不接机台。没有电平、时序集和真实采样。CSV 不是 .pat。
每个 frame 代表一次独立的 CS# 有效区间，clock 从 1 开始。
一个三元组依次是发出的字节、空时钟数、模拟状态位或数据比较符号。
"""
import argparse
import csv
from pathlib import Path
import sys
import tempfile
import unittest


def trace(row, col, expected, replies):
    def integer(x, limit):
        return type(x) is int and 0 <= x < limit

    if not (integer(row, 65536) and integer(col, 2048)):
        raise ValueError("只读主数据区的一个字节")
    if not integer(expected, 256):
        raise ValueError("期望值必须是一个字节")

    yield (0x13, 0, row >> 8, row & 255), 0, ""
    for s in replies:
        if not integer(s, 256):
            raise ValueError("状态必须是一个字节")
        yield (0x0F, 0xC0), 0, f"{s:08b}"
        if s & 1:
            continue
        if ((s >> 4) & 3) == 2:
            raise ValueError("ECC 报告不可纠正错误")
        break
    else:
        raise TimeoutError("模拟轮询次数用尽")

    cmp_so = "".join("H" if b == "1" else "L" for b in f"{expected:08b}")
    yield (0x03, col >> 8, col & 255), 8, cmp_so


def show(frames):
    for tx, dummy, so in frames:
        msg = "TX " + " ".join(f"{b:02X}" for b in tx)
        if dummy:
            msg += f" | DUMMY {dummy} | SO {so}"
        elif so:
            msg += f" | RX {int(so, 2):02X}"
        print(msg)


# 事先写好的题面。数据来自假设，不依赖 trace 的地址拆分和期望参数。
MEMORY = {
    (0, 0x10): 0x3C, (0, 0x11): 0xA7,
    (2, 0x10): 0x96, (2, 0x11): 0x27,
    (3, 0x10): 0xD1, (3, 0x11): 0x4B,
    (0x0102, 0x10): 0xB2, (0x0102, 0x11): 0x6D,
}
HEADER = ["frame", "clock", "SI", "SO_sim", "SO_cmp"]


def example():
    return trace(2, 0x10, 0x96, [0x01, 0x00])


def clocks(frames):
    """SI 的 - 表示这份练习不指定，SO_cmp 的 X 表示不比较。"""
    for number, (tx, dummy, so) in enumerate(frames, 1):
        bits = "".join(f"{byte:08b}" for byte in tx)
        for i, bit in enumerate(bits, 1):
            yield number, i, bit, "-", "X"
        for i in range(dummy):
            yield number, len(bits) + i + 1, "-", "-", "X"
        for i, bit in enumerate(so, len(bits) + dummy + 1):
            if tx[0] == 0x0F:
                yield number, i, "-", bit, "X"
            else:
                yield number, i, "-", "-", bit


def export_csv(path):
    with Path(path).open("x", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(HEADER)
        out.writerows(clocks(example()))


def check_csv(path):
    """只认正文的主例，独立检查从磁盘重新读到的 120 拍，不调用生成器。"""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != HEADER:
            raise ValueError("表头不匹配")
        blocks = []
        for number, size in enumerate((32, 24, 24, 40), 1):
            block = []
            for clk in range(1, size + 1):
                pos = f"F{number} K{clk}"
                row = next(reader, None)
                if not row or len(row) != 5 or row[:2] != [str(number), str(clk)]:
                    raise ValueError(pos + " 缺行、列数或拍号错误")
                si, sim, cmp_so = row[2:]
                tx_len = (32, 16, 16, 24)[number - 1]
                if clk <= tx_len:
                    ok = si in ("0", "1") and sim == "-" and cmp_so == "X"
                elif number in (2, 3):
                    ok = si == "-" and sim in ("0", "1") and cmp_so == "X"
                elif clk <= 32:
                    ok = (si, sim, cmp_so) == ("-", "-", "X")
                else:
                    ok = si == sim == "-" and cmp_so in ("H", "L")
                if not ok:
                    raise ValueError(pos + " 信号方向、空时钟或比较位置错误")
                block.append((si, sim, cmp_so))
            blocks.append(block)
        if next(reader, None) is not None:
            raise ValueError("120 拍后仍有内容")

    # 从大端位流做整段还原，直接对照纸上的常数。
    def field(frame, start, stop, pin):
        return int("".join(x[pin] for x in frame[start:stop]), 2)

    page, busy, ready, cache = blocks
    if field(page, 0, 16, 0) != 0x1300:
        raise ValueError("F1 K1–16 需要 13 00")
    ra = field(page, 16, 32, 0)
    if ra != 2:
        raise ValueError(f"F1 K17–32 行地址 {ra:04X}，应为 0002")
    for n, frame in enumerate((busy, ready), 2):
        if field(frame, 0, 16, 0) != 0x0FC0:
            raise ValueError(f"F{n} 需要 0F C0")
        status = field(frame, 16, 24, 1)
        if status != (1 if n == 2 else 0):
            raise ValueError(f"F{n} 模拟状态 {status:02X} 与主例 01 → 00 不符")
    if field(cache, 0, 8, 0) != 3:
        raise ValueError("F4 K1–8 应为 03")
    ca = field(cache, 8, 24, 0)
    if ca != 0x10:
        raise ValueError(f"F4 K9–24 列字段 {ca:04X}，应为 0010")
    reference = MEMORY[ra, ca]
    result = 0
    for i, (_, _, symbol) in enumerate(cache[32:]):
        value = int(symbol == "H")
        if value != (reference >> (7 - i)) & 1:
            raise ValueError(f"F4 K{33+i} SO bit{7-i} 比较错误，应对照 {reference:02X}")
        result = result * 2 + value
    return f"OK  F1–F4  120 SCLK  RA={ra:04X}  CA={ca:04X}  SO={result:02X}"


def replay(frames, cached_row=0):
    """只模拟已完成且成功的选页和缓存寻址。故意漏选页时沿用旧缓存。"""
    for tx, _, _ in frames:
        if tx[0] == 0x13:
            cached_row = int.from_bytes(bytes(tx[2:]), "big")
        if tx[0] == 0x03:
            ca = int.from_bytes(bytes(tx[1:]), "big") & 0xFFF
            return MEMORY[cached_row, ca]
    raise ValueError("未读缓存")


def demo():
    for target, col, select in [(0, 16, False), (2, 16, False), (2, 16, True),
                                (2, 17, True), (3, 16, True), (0x0102, 16, True)]:
        answer = MEMORY[target, col]
        frames = list(trace(target, col, answer, [1, 0]))
        # 每组独立从上电预读页 0 出发，漏选页时直接读现有缓存。
        observed = replay(frames if select else frames[-1:])
        label = "发 13" if select else "漏 13"
        match = "相同" if answer == observed else "不同"
        print(f"RA={target:04X} CA={col:04X}  {label}  期望 {answer:02X}  模拟 {observed:02X}  {match}")


class TestTrace(unittest.TestCase):
    def test_main(self):
        frames = list(example())
        self.assertEqual(frames, [
            ((19, 0, 0, 2), 0, ""),
            ((15, 192), 0, "00000001"),
            ((15, 192), 0, "00000000"),
            ((3, 0, 16), 8, "HLLHLHHL"),
        ])
        self.assertEqual(len(list(clocks(frames))), 120)

    def test_startup_cache(self):
        self.assertEqual(replay(list(example())[-1:]), 0x3C)
        self.assertEqual(replay(example()), 0x96)
        self.assertEqual(replay(list(example())[-1:], 3), 0xD1)

    def test_different_addresses(self):
        for (row, col), expected in MEMORY.items():
            frames = list(trace(row, col, expected, [0]))
            self.assertEqual(replay(frames), expected)
            self.assertEqual(len(list(clocks(frames))), 96)

    def test_high_byte(self):
        frames = list(trace(0x0102, 16, 0xB2, [1, 0]))
        self.assertEqual(frames[0][0], (0x13, 0, 1, 2))
        self.assertEqual(frames[-1][:2], ((3, 0, 16), 8))

    def test_boundaries(self):
        last = list(trace(65535, 2047, 255, [0]))
        self.assertEqual(last[0][0], (19, 0, 255, 255))
        self.assertEqual(last[-1], ((3, 7, 255), 8, "HHHHHHHH"))
        self.assertEqual(list(trace(0, 0, 0, [0]))[-1][2], "LLLLLLLL")
        for args in [(-1, 0, 0), (65536, 0, 0), (2, -1, 0), (2, 2048, 0),
                     (2, 16, 256), (2, 16, -1), (2.1, 16, 0), (2, False, 0)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                list(trace(*args, [0]))

    def assert_stops(self, replies, error):
        emitted = []
        with self.assertRaises(error):
            for tx, _, _ in trace(2, 16, 0x96, replies):
                emitted.append(tx[0])
        self.assertNotIn(3, emitted)

    def test_timeout(self):
        self.assert_stops([1, 1], TimeoutError)
        self.assert_stops([], TimeoutError)

    def test_uncorrectable(self):
        self.assert_stops([0x20], ValueError)
        self.assert_stops([1, 0x22], ValueError)

    def test_corrected(self):
        for reply in (0x10, 0x30, 0x02):
            result = list(trace(2, 16, 0x96, [0x21, reply, 0x20]))
            self.assertEqual(result[-1][0][0], 3)
            self.assertEqual(len(result), 4)

    def test_bad_status(self):
        for bad in (256, -1, "00", True, 0.5):
            self.assert_stops([bad], ValueError)


class TestCSV(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "read.csv"
        export_csv(self.path)
        with self.path.open(newline="", encoding="utf-8") as f:
            self.records = list(csv.reader(f))

    def reject(self, pattern):
        with self.path.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(self.records)
        with self.assertRaisesRegex(ValueError, pattern):
            check_csv(self.path)

    def test_roundtrip(self):
        self.assertEqual(len(self.records), 121)
        self.assertEqual(self.records[113], ["4", "33", "-", "-", "H"])
        self.assertIn("SO=96", check_csv(self.path))

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            export_csv(self.path)

    def test_wrong_row(self):
        self.records[32][2] = "1"
        self.reject("行地址 0003")

    def test_wrong_col(self):
        self.records[104][2] = "1"
        self.reject("列字段 0011")

    def test_missing_clock(self):
        self.records.pop(112)
        self.reject("F4 K32")

    def test_early_comparison(self):
        self.records[112][4] = "H"
        self.reject("F4 K32")

    def test_wrong_msb(self):
        self.records[113][4] = "L"
        self.reject("F4 K33 SO bit7")

    def test_status_stuck(self):
        self.records[80][3] = "1"
        self.reject("F3 模拟状态")

    def test_trailing_row(self):
        self.records.append(self.records[-1])
        self.reject("120 拍后")


def main():
    parser = argparse.ArgumentParser(description="单线 SPI NAND 读操作练习，仅供离线学习")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--demo", action="store_true", help="比较选页、漏选页与换列")
    action.add_argument("--csv", type=Path, metavar="FILE", help="新建主例逐拍表")
    action.add_argument("--check", type=Path, metavar="FILE", help="回读逐拍表，按固定主例核对")
    action.add_argument("--self-test", action="store_true", help="运行自检")
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    try:
        if args.demo:
            demo()
        elif args.csv:
            export_csv(args.csv)
            print(f"已新建 {args.csv}，共 120 拍")
        elif args.check:
            print(check_csv(args.check))
        else:
            show(example())
        return 0
    except FileExistsError:
        print("文件已存在，请换一个新文件名。", file=sys.stderr)
        return 2
    except (ValueError, TimeoutError, OSError, csv.Error) as exc:
        print(f"检查失败  {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Check P6 ports, unmodified testbench, MDU timing, and D-stage interlocks."""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITE = re.compile(r"^\s*(\d+)@([0-9a-f]{8}): \$\s*(\d+) <= ([0-9a-f]{8})$", re.M)
TRACE = re.compile(
    r"^TRACE (\d+) ([0-9a-f]{8}) ([01]) ([01]) ([01]) "
    r"([0-9a-f]{8}) ([0-9a-f]{8}) ([01])$", re.M
)
MONITOR = """module p6_monitor;
    always @(negedge mips_txt.clk)
        if (!mips_txt.reset)
            $display("TRACE %0d %h %b %b %b %h %h %b",
                $time, mips_txt.uut.D_PC, mips_txt.uut.stall,
                mips_txt.uut.start, mips_txt.uut.buzy,
                mips_txt.uut.HI, mips_txt.uut.LO, mips_txt.uut.need_mdu);
endmodule
"""


def run(arguments, directory):
    result = subprocess.run(arguments, cwd=directory, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(f"Command failed: {arguments}\n{result.stdout}{result.stderr}")
    return result.stdout


def compile_rtl(args, directory):
    image = directory / "test.vvp"
    image.unlink(missing_ok=True)
    result = subprocess.run(
        [args.iverilog, "-g2005", "-s", "mips_txt", "-s", "p6_monitor",
         "-o", image.name, "-f", "files.f", "monitor.v"],
        cwd=directory, capture_output=True, text=True, timeout=30,
    )
    emitted_image = result.returncode in (-1073741819, 0xC0000005) and image.is_file() and not result.stderr
    if result.returncode and not emitted_image:
        raise RuntimeError(f"Icarus failed: {result.stdout}{result.stderr}")


def i_type(op, rs=0, rt=0, imm=0):
    return op << 26 | rs << 21 | rt << 16 | (imm & 0xffff)


def r_type(fn, rs=0, rt=0, rd=0):
    return rs << 21 | rt << 16 | rd << 11 | fn


class Program:
    def __init__(self):
        self.code = []
        self.expected = {}

    def add(self, instruction, register=0, value=0):
        pc = 0x3000 + len(self.code) * 4
        self.code.append(instruction)
        if register:
            self.expected[pc] = (register, value & 0xffffffff)
        return pc

    def ori(self, register, value):
        return self.add(i_type(13, rt=register, imm=value), register, value)

    def mf(self, fn, register, value):
        return self.add(r_type(fn, rd=register), register, value)

    def finish(self):
        self.code.extend([(2 << 26) | ((0x3000 + len(self.code) * 4) >> 2), 0])
        return "".join(f"{word:08x}\n" for word in self.code + [0] * (4096 - len(self.code)))


def simulate(args, directory, name, program):
    (directory / "code.txt").write_text(program.finish(), encoding="ascii")
    log = run([args.vvp, "test.vvp"], directory)
    actual = {}
    for _, pc, register, value in WRITE.findall(log):
        pc = int(pc, 16)
        if pc in actual:
            raise AssertionError(f"{name}: repeated write at {pc:08x}")
        actual[pc] = (int(register), int(value, 16))
    if actual != program.expected:
        raise AssertionError(f"{name}: writes differ\nexpected {program.expected}\nactual {actual}\n{log}")
    rows = []
    for time, pc, stall, start, busy, hi, lo, need in TRACE.findall(log):
        rows.append(dict(time=int(time), pc=int(pc, 16), stall=int(stall), start=int(start),
                         busy=int(busy), hi=int(hi, 16), lo=int(lo, 16), need=int(need)))
    if not rows:
        raise AssertionError(f"{name}: missing pipeline trace\n{log}")
    return rows


def check_standard(args, directory):
    p = Program()
    p.ori(1, 17)
    p.ori(2, 3)
    p.add(r_type(0x18, 1, 2))
    independent = p.ori(20, 1)
    p.mf(0x12, 3, 51)
    p.mf(0x10, 4, 0)
    p.add(r_type(0x1a, 1, 2))
    p.mf(0x12, 5, 5)
    p.mf(0x10, 6, 2)
    p.add(i_type(8, rt=7, imm=-17), 7, -17)
    p.add(r_type(0x18, 7, 2))
    p.mf(0x10, 8, -1)
    p.mf(0x12, 9, -51)
    p.add(r_type(0x1a, 7, 2))
    p.mf(0x12, 10, -5)
    p.mf(0x10, 11, -2)
    p.add(r_type(0x19, 7, 2))
    p.mf(0x10, 12, 2)
    p.mf(0x12, 13, -51)
    p.add(r_type(0x1b, 7, 2))
    p.mf(0x12, 14, 0xffffffef // 3)
    p.mf(0x10, 15, 0xffffffef % 3)
    p.add(r_type(0x11, 1))
    p.add(r_type(0x13, 2))
    p.mf(0x10, 16, 17)
    p.mf(0x12, 17, 3)
    p.add(i_type(0x3f))
    p.mf(0x10, 18, 3)
    p.mf(0x12, 19, 17)
    p.add(i_type(15, rt=21, imm=0x80ff), 21, 0x80ff0000)
    p.add(i_type(13, rs=21, rt=21, imm=0x7f01), 21, 0x80ff7f01)
    p.add(i_type(43, rt=21))
    p.add(i_type(40, rt=21, imm=5))
    p.add(i_type(41, rt=21, imm=6))
    p.add(i_type(32, rt=22, imm=3), 22, -128)
    p.add(i_type(32, rt=23, imm=2), 23, -1)
    p.add(i_type(33, rt=24, imm=2), 24, -32513)
    p.add(i_type(35, rt=25, imm=4), 25, 0x7f010100)
    p.add(i_type(35, rt=26), 26, 0x80ff7f01)
    load_use = p.add(r_type(0x13, 26))
    p.mf(0x12, 27, 0x80ff7f01)
    rows = simulate(args, directory, "standard", p)
    if sum(row["stall"] for row in rows if row["pc"] == load_use) != 1:
        raise AssertionError("mtlo must retain its E-stage GPR use time")
    if any(row["stall"] for row in rows if row["pc"] == independent):
        raise AssertionError("An independent instruction stalled on MDU")
    durations = []
    index = 0
    while index < len(rows):
        if rows[index]["start"]:
            count = 0
            index += 1
            while index < len(rows) and rows[index]["busy"]:
                count += 1
                index += 1
            durations.append(count)
        else:
            index += 1
    if durations != [5, 10, 5, 10, 5, 10]:
        raise AssertionError(f"Unexpected MDU busy durations: {durations}")


def check_dynamic(args, directory):
    p = Program()
    p.ori(1, 0x11)
    p.ori(2, 0x22)
    p.add(i_type(0x3e, 1, 2, 0x0205))
    p.mf(0x10, 3, 0x11)
    p.mf(0x12, 4, 0x22)
    p.add(i_type(0x3e, 2, 1, 0x0003))
    p.mf(0x10, 5, 0x22)
    p.mf(0x12, 6, 0x11)
    p.add(i_type(0x3e, 1, 2, 0))
    p.mf(0x10, 7, 0x11)
    p.mf(0x12, 8, 0x22)
    # The older M-stage read samples HI before the younger E-stage write.
    p.add(i_type(0x3c, imm=9 << 11), 9, 0x11)
    p.add(r_type(0x11, 2))
    p.mf(0x10, 10, 0x22)
    # Each path writes one register and reads the other register in M.
    p.add(i_type(0x37, 1, 2, 11 << 11), 11, 0x22)
    p.add(i_type(0x37, 2, 1, 12 << 11), 12, 0x22)
    p.ori(2, 3)
    p.add(i_type(0x36, 1, 2))
    p.ori(2, 1)
    p.mf(0x12, 13, 0x11)
    rows = simulate(args, directory, "dynamic", p)
    start = next(index for index, row in enumerate(rows) if row["start"])
    values = [(row["hi"], row["lo"], row["busy"]) for row in rows[start + 1:start + 7]]
    if values != [(0, 0, 1), (0, 0, 1), (0x11, 0, 1),
                  (0x11, 0, 1), (0x11, 0, 1), (0x11, 0x22, 0)]:
        raise AssertionError(f"Different HI/LO lag timing failed: {values}")
    starts = [index for index, row in enumerate(rows) if row["start"]]
    if len(starts) != 3 or [row["busy"] for row in rows[starts[2] + 1:starts[2] + 5]] != [1, 1, 1, 0]:
        raise AssertionError("Runtime GPR lag must be latched at launch")


def check_conditions(args, directory):
    p = Program()
    p.ori(1, 17)
    p.ori(2, 34)
    p.ori(3, 0)
    p.add(i_type(0x3e, 1, 2, 0x0606))
    known_false = p.add(i_type(0x38, 3, 2))
    unknown_false = p.add(i_type(0x39, 3, 2))
    p.add(i_type(0x3e, 1, 2, 0x0606))
    encoding_false = p.add(i_type(0x3b, 1))
    memory_unknown = p.add(i_type(0x3a, imm=4 << 11), 4, 0)
    p.add(i_type(0x3e, 1, 2, 0x0606))
    known_true = p.add(i_type(0x38, 1, 2))
    p.mf(0x12, 5, 34)
    # A D-use condition must use a forwarded, ready value after a load.
    p.add(i_type(43, rt=1))
    p.add(i_type(35, rt=6), 6, 17)
    ready_condition = p.add(i_type(0x38, 6, 2))
    rows = simulate(args, directory, "conditions", p)
    for pc in [known_false, encoding_false]:
        if any(row["stall"] for row in rows if row["pc"] == pc):
            raise AssertionError(f"Known false condition stalled at {pc:08x}")
    for pc in [unknown_false, memory_unknown, known_true]:
        if not any(row["stall"] and row["need"] for row in rows if row["pc"] == pc):
            raise AssertionError(f"Missing MDU interlock at {pc:08x}")
    if sum(row["stall"] for row in rows if row["pc"] == ready_condition) != 2:
        raise AssertionError("The D-use condition must retain two load-use stalls")


def check_diagnostics(args, directory):
    cases = [
        ("p5", "E { mdu_write_lo(0, 0); }", "requires --buaa=p6"),
        ("p5", "E { if (0) mdu_write_hi(0, 0); }", "requires --buaa=p6"),
        ("p6", "D { x: 32 = mdu_read_hi(); }", "only available in E or M"),
        ("p6", "M { mdu_write_lo(0, 0); }", "only available in E"),
        ("p6", "E { if (ins[0]) mdu_write_hi(1, 0); else mdu_write_hi(2, 0); }",
         "at most one mdu_write_hi"),
        ("p6", "E { for (i = 0; i < 2; i = i + 1) mdu_write_lo(i, 0); }",
         "at most one mdu_write_lo"),
    ]
    for index, (target, body, diagnostic) in enumerate(cases):
        source = directory / f"invalid-{index}.mdr"
        source.write_text("check { match(ins[31:26] == 6'h3f); " + body + " }\n", encoding="ascii")
        result = subprocess.run([args.mdrframe, f"--buaa={target}", "--emit=ir", str(source)],
                                capture_output=True, text=True)
        if not result.returncode or diagnostic not in result.stderr:
            raise AssertionError(f"Missing diagnostic '{diagnostic}': {result.stderr}")

    switch = directory / "switch"
    run([args.mdrframe, "--buaa=p5", "-o", str(switch), str(ROOT / "examples/p5.mdr")], ROOT)
    run([args.mdrframe, "--buaa=p6", "-o", str(switch), str(ROOT / "examples/p6.mdr")], ROOT)
    if (switch / "IM.v").exists() or (switch / "DM.v").exists():
        raise AssertionError("Switching to P6 retained generated internal memory")
    run([args.mdrframe, "--buaa=p5", "-o", str(switch), str(ROOT / "examples/p5.mdr")], ROOT)
    if (switch / "MDU.v").exists() or (switch / "mips_tb.v").read_bytes() != (ROOT / "rtl/mips_tb.v").read_bytes():
        raise AssertionError("Switching to P5 did not restore its target resources")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mdrframe", required=True)
    parser.add_argument("--iverilog", required=True)
    parser.add_argument("--vvp", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.mdrframe = str(Path(args.mdrframe).resolve())
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "combined.mdr"
    source.write_text((ROOT / "examples/p6.mdr").read_text(encoding="utf-8") + "\n" +
                      (ROOT / "tests/p6_extensions.mdr").read_text(encoding="utf-8"), encoding="utf-8")
    run([args.mdrframe, "-o", str(directory), str(source)], ROOT)
    expected_tb = (ROOT / "rtl/p6/mips_tb.v").read_bytes()
    if hashlib.sha256((directory / "mips_tb.v").read_bytes()).digest() != hashlib.sha256(expected_tb).digest():
        raise AssertionError("P6 testbench changed during generation")
    if (directory / "IM.v").exists() or (directory / "DM.v").exists():
        raise AssertionError("P6 memory must be external")
    for name in (directory / "files.f").read_text().splitlines():
        path = directory / name
        if name != "mips_tb.v" and "$display" in path.read_text():
            raise AssertionError(f"P6 CPU contains $display in {path.name}")
    for name in ["DCtrl", "ECtrl", "MCtrl"]:
        if "DECODE_INSTRUCTIONS(IR, valid)" not in (directory / f"{name}.v").read_text():
            raise AssertionError(f"{name} must use shared decode")
    (directory / "monitor.v").write_text(MONITOR, encoding="ascii")
    compile_rtl(args, directory)
    check_standard(args, directory)
    check_dynamic(args, directory)
    check_conditions(args, directory)
    check_diagnostics(args, directory)
    print("P6 testbench, MDU timing, dynamic lag, conditional interlocks, and byte lanes passed")


if __name__ == "__main__":
    main()


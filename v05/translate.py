from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from capstone.x86_const import *
from elftools.elf.elffile import ELFFile

with open("probe.o", "rb") as f:
    elf = ELFFile(f)
    assert elf.elfclass == 32
    assert elf["e_machine"] == "EM_386"

    section = elf.get_section_by_name(".text")
    data = section.data()

    for sec in elf.iter_sections():
        if sec["sh_type"] in ("SHT_REL", "SHT_RELA"):
            if elf.get_section(sec["sh_info"]).name == ".text":
                if sec.num_relocations():
                    raise RuntimeError("Unresolved code relocations")

    symbols = elf.get_section_by_name(".symtab")
    entry = symbols.get_symbol_by_name("probe")[0]["st_value"]

decoder = Cs(CS_ARCH_X86, CS_MODE_32)
decoder.detail = True

instructions = list(decoder.disasm(data, 0))
addresses = {ins.address for ins in instructions}
returns = set()

if sum(ins.size for ins in instructions) != len(data):
    raise RuntimeError("Incomplete instruction decoding")

def label(address):
    if address not in addresses:
        raise RuntimeError(f"Invalid branch target {address}")
    return f"L_{address:x}"

def reg(ins, op):
    name = ins.reg_name(op.reg)
    if name not in ("eax", "ebx", "ecx", "edx",
                    "esi", "edi", "ebp", "esp"):
        raise RuntimeError(f"Unsupported register: {name}")
    return name

def address(ins, op):
    m = op.mem
    base = ins.reg_name(m.base) if m.base else "0"
    index = ins.reg_name(m.index) if m.index else "0"
    return f"(uint32_t)({base} + {index} * {m.scale}u + ({m.disp}))"

def value(ins, op):
    if op.type == X86_OP_REG:
        return reg(ins, op)
    if op.type == X86_OP_IMM:
        return f"{op.imm & 0xffffffff}u"
    if op.type == X86_OP_MEM and op.size == 4:
        return f"read32({address(ins, op)})"
    raise RuntimeError("Unsupported operand")

body = []

from collections import Counter
errors = []
for ins in instructions:
    try:
        m = ins.mnemonic
        o = ins.operands
        body.append(f"{label(ins.address)}:")

        if m == "mov":
            body.append(f"    {reg(ins,o[0])} = {value(ins,o[1])};")

        elif m == "lea":
            body.append(f"    {reg(ins,o[0])} = {address(ins,o[1])};")

        elif m in ("add", "sub", "xor", "and", "or"):
            if o[0].type != X86_OP_REG or o[0].size != 4:
                raise RuntimeError("Expected a 32-bit register destination")
            r = reg(ins,o[0])
            operator = {"add":"+=", "sub":"-=", "xor":"^=", "and":"&=", "or":"|="}[m]
            body.append(f"    {r} {operator} {value(ins,o[1])};")
            body.append(f"    zf = ({r} == 0);")

        elif m == "test":
            body.append(f"    zf = (({value(ins,o[0])} & {value(ins,o[1])}) == 0);")

        elif m == "cmp":
            body.append(f"    zf = ({value(ins,o[0])} == {value(ins,o[1])});")

        elif m in ("je", "jz", "jne", "jnz"):
            condition = "zf" if m in ("je","jz") else "!zf"
            body.append(f"    if ({condition}) goto {label(o[0].imm)};")

        elif m == "push":
            body.append("    esp -= 4;")
            body.append(f"    write32(esp, {value(ins,o[0])});")

        elif m == "pop":
            body.append(f"    {reg(ins,o[0])} = read32(esp);")
            body.append("    esp += 4;")

        elif m == "call":
            ret = ins.address + ins.size
            returns.add(ret)
            body.append("    esp -= 4;")
            body.append(f"    write32(esp, {ret}u);")
            body.append(f"    if (fault) return 1;")
            body.append(f"    goto {label(o[0].imm)};")

        elif m == "ret":
            body.append("    target = read32(esp);")
            body.append("    esp += 4;")
            body.append("    goto dispatch_return;")

        elif m == "nop":
            body.append("    ;")

        else:
            raise RuntimeError(f"Unsupported instruction: {m}")

        body.append("    if (fault) return 1;")


    except RuntimeError as exc:
        errors.append(f"0x{ins.address:04x} {ins.mnemonic} {ins.op_str} ({exc})")

counts = Counter(i.mnemonic for i in instructions)
print(f"Static translation coverage {len(instructions)-len(errors)}/{len(instructions)} instructions")
print("Mnemonic counts", " ".join(f"{k}={v}" for k,v in sorted(counts.items())))
if errors:
    for error in errors:
        print("Unsupported", error)
    raise SystemExit(1)

header = """
#include <stdint.h>
#include <string.h>

static unsigned char memory[4096];
static int fault;

static uint32_t read32(uint32_t a) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a]
        | ((uint32_t)memory[a+1] << 8)
        | ((uint32_t)memory[a+2] << 16)
        | ((uint32_t)memory[a+3] << 24);
}

static void write32(uint32_t a, uint32_t v) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return;
    }
    for (unsigned i = 0; i < 4; i++)
        memory[a+i] = v >> (8*i);
}

int translated_probe(
    const uint32_t *values,
    unsigned count,
    uint32_t *result
) {
    uint32_t eax=0, ebx=0, ecx=0, edx=0;
    uint32_t esi=0, edi=0, ebp=0, esp=3840;
    uint32_t target=0;
    int zf=0;

    if (count > 64) return 1;

    memset(memory, 0, sizeof(memory));
    fault = 0;

    for (unsigned i=0; i<count; i++)
        write32(256+i*4, values[i]);

    write32(esp, 0xffffffffu);
    write32(esp+4, 256);
    write32(esp+8, count);
"""

tail = [
    "    return 1;",
    "dispatch_return:",
    "    if (fault) return 1;",
    "    switch(target) {",
    "    case 0xffffffffu: *result=eax; return 0;"
]

for ret in sorted(returns):
    tail.append(f"    case {ret}u: goto {label(ret)};")

tail.extend(["    default: return 1;", "    }", "}"])

source = (
    header + f"\n    goto {label(entry)};\n" +
    "\n".join(body + tail) + "\n"
)

open("translated.c", "w").write(source)

print(f"Translated {len(instructions)} instructions")
print(f"Function return addresses: {len(returns)}")
print("Generated translated.c")

import os
from collections import Counter
from itertools import islice

from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from capstone.x86_const import *
from elftools.common.exceptions import ELFError
from elftools.elf.descriptions import describe_reloc_type
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from elftools.elf.sections import SymbolTableSection

class InputError(Exception):
    """The guest object is invalid or outside the supported input format."""


def load_probe(path):
    with open(path, "rb") as f:
        elf = ELFFile(f)
        if elf.elfclass != 32 or not elf.little_endian or elf["e_machine"] != "EM_386":
            raise InputError("Expected a little-endian ELF32 i386 object")
        if elf["e_type"] != "ET_REL":
            raise InputError("Expected a relocatable ELF object (ET_REL)")
        if elf["e_version"] != "EV_CURRENT" or elf["e_ehsize"] != 52:
            raise InputError("Invalid ELF32 header")
        size = os.fstat(f.fileno()).st_size
        section_offset = elf["e_shoff"]
        if (section_offset < 52 or elf["e_shentsize"] != 40
                or section_offset + 40 > size):
            raise InputError("Invalid ELF32 section table")
        section_count = elf.num_sections()
        if not section_count or section_offset + section_count * 40 > size:
            raise InputError("ELF section table extends beyond end of file")
        if not 0 < elf.get_shstrndx() < section_count:
            raise InputError("Invalid ELF section-name table index")

        sections = list(elf.iter_sections())
        for sec in sections[1:]:
            if sec["sh_type"] != "SHT_NOBITS" and sec["sh_offset"] + sec["sh_size"] > size:
                raise InputError(f"Section {sec.name!r} extends beyond end of file")

        text_sections = [(index, sec) for index, sec in enumerate(sections) if sec.name == ".text"]
        if len(text_sections) != 1:
            raise InputError("Expected exactly one .text section")
        text_index, text = text_sections[0]
        if (text["sh_type"] != "SHT_PROGBITS" or text["sh_flags"] & 0x6 != 0x6
                or text["sh_flags"] & 0x800 or not text["sh_size"] or text["sh_addr"] != 0):
            raise InputError("Expected a nonempty, executable, uncompressed .text section at address 0")
        symbols = next((sec for sec in sections if sec.name == ".symtab"), None)
        if (not isinstance(symbols, SymbolTableSection) or symbols["sh_type"] != "SHT_SYMTAB"
                or symbols["sh_entsize"] != 16 or symbols["sh_size"] % 16):
            raise InputError("Missing or invalid ELF .symtab")
        entries = symbols.get_symbol_by_name("probe") or []
        if len(entries) != 1:
            raise InputError("Expected exactly one probe symbol")
        entry = entries[0]
        if (entry["st_shndx"] != text_index
                or entry["st_info"]["type"] not in ("STT_FUNC", "STT_NOTYPE")
                or entry["st_value"] >= text["sh_size"]
                or entry["st_value"] + entry["st_size"] > text["sh_size"]):
            raise InputError("Probe symbol is outside .text or has an invalid type")

        for sec in sections:
            if not isinstance(sec, RelocationSection):
                continue
            if not 0 < sec["sh_info"] < section_count:
                raise InputError(f"Invalid relocation target index in {sec.name}")
            if sec["sh_info"] != text_index:
                continue
            width = 12 if sec.is_RELA() else 8
            if sec["sh_entsize"] != width or sec["sh_size"] % width:
                raise InputError(f"Invalid relocation entry size in {sec.name}")
            linked_index = sec["sh_link"]
            if not 0 < linked_index < section_count or not isinstance(sections[linked_index], SymbolTableSection):
                raise InputError(f"Invalid relocation symbol table in {sec.name}")
            linked = sections[linked_index]
            if linked["sh_entsize"] != 16 or linked["sh_size"] % 16:
                raise InputError(f"Invalid relocation symbol table entries in {sec.name}")
            count = sec.num_relocations()
            if count:
                for relocation in islice(sec.iter_relocations(), 8):
                    offset = relocation["r_offset"]
                    symbol_index = relocation["r_info_sym"]
                    if offset >= text["sh_size"] or symbol_index >= linked.num_symbols():
                        raise InputError(f"Invalid .text relocation in {sec.name} at offset 0x{offset:x}")
                    kind = describe_reloc_type(relocation["r_info_type"], elf)
                    name = linked.get_symbol(symbol_index).name
                    print(f"Unsupported .text relocation at 0x{offset:04x}: {kind}, symbol {name!r}")
                raise InputError(f"{count} unresolved .text relocation(s) in {sec.name}")
        return text.data(), entry["st_value"]


try:
    data, entry = load_probe("probe.o")
except (InputError, ELFError, OSError) as exc:
    print(f"Invalid probe.o: {exc}")
    raise SystemExit(1) from None

decoder = Cs(CS_ARCH_X86, CS_MODE_32)
decoder.detail = True

instructions = list(decoder.disasm(data, 0))
addresses = {ins.address for ins in instructions}
returns = set()

decoded_size = sum(ins.size for ins in instructions)
if decoded_size != len(data):
    print(f"Incomplete .text decoding at offset 0x{decoded_size:x}")
    raise SystemExit(1)
if entry not in addresses:
    print(f"Probe symbol at 0x{entry:x} is not an instruction boundary")
    raise SystemExit(1)

def label(address):
    if address not in addresses:
        raise RuntimeError(f"Invalid branch target {address}")
    return f"L_{address:x}"

def reg(ins, op):
    name = ins.reg_name(op.reg)
    if name in ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp"):
        return name, 32, name
    if name in ("al", "cl", "dl", "bl"):
        base = {"al":"eax", "cl":"ecx", "dl":"edx", "bl":"ebx"}[name]
        return name, 8, base
    if name in ("ah", "ch", "dh", "bh"):
        base = {"ah":"eax", "ch":"ecx", "dh":"edx", "bh":"ebx"}[name]
        return name, 8, base
    raise RuntimeError(f"Unsupported register: {name}")

def address(ins, op):
    if op.type != X86_OP_MEM or ins.addr_size != 4:
        raise RuntimeError("Expected a 32-bit effective address")
    m = op.mem
    base = ins.reg_name(m.base) if m.base else "0"
    index = ins.reg_name(m.index) if m.index else "0"
    return f"(uint32_t)({base} + {index} * {m.scale}u + ({m.disp}))"

def value(ins, op):
    if op.type == X86_OP_REG:
        rname, rsize, rbase = reg(ins, op)
        if rsize == 8:
            if rname in ("al", "cl", "dl", "bl"):
                return f"({rbase} & 0xffu)"
            else:
                return f"(({rbase} >> 8) & 0xffu)"
        return rbase
    if op.type == X86_OP_IMM:
        return f"{op.imm & 0xffffffff}u"
    if op.type == X86_OP_MEM:
        if op.size == 4:
            return f"read32({address(ins, op)})"
        if op.size == 1:
            return f"read8({address(ins, op)})"
        raise RuntimeError(f"Unsupported memory operand width: {op.size}")
    raise RuntimeError("Unsupported operand")

body = []
errors = []

for ins in instructions:
    try:
        m = ins.mnemonic
        o = ins.operands
        body.append(f"{label(ins.address)}:")
        if ins.prefix[1] and m not in ("lea", "nop"):
            raise RuntimeError("Segment override prefixes are unsupported")
        if ins.prefix[0]:
            raise RuntimeError("LOCK and repeat prefixes are unsupported")

        if m == "mov":
            if o[0].type == X86_OP_REG:
                rname, rsize, rbase = reg(ins, o[0])
                val = value(ins, o[1])
                if rsize == 8:
                    if rname in ("al", "cl", "dl", "bl"):
                        body.append(f"    {rbase} = ({rbase} & 0xffffff00u) | ({val} & 0xffu);")
                    else:
                        body.append(f"    {rbase} = ({rbase} & 0xffff00ffu) | (({val} & 0xffu) << 8);")
                else:
                    body.append(f"    {rbase} = {val};")
            elif o[0].type == X86_OP_MEM and o[0].size == 4:
                body.append(f"    write32({address(ins, o[0])}, {value(ins, o[1])});")
            else:
                raise RuntimeError("Unsupported mov destination")

        elif m == "lea":
            if o[0].type != X86_OP_REG or o[0].size != 4:
                raise RuntimeError("Expected 32-bit register destination for lea")
            rname, _, rbase = reg(ins, o[0])
            m_op = o[1]
            if m_op.type == X86_OP_MEM and ins.addr_size == 4 and m_op.mem.base == o[0].reg and m_op.mem.index == 0 and m_op.mem.disp == 0:
                body.append("    ;")
            else:
                body.append(f"    {rbase} = {address(ins, m_op)};")

        elif m in ("add", "sub", "xor", "and", "or"):
            if o[0].type != X86_OP_REG or o[0].size != 4:
                raise RuntimeError("Expected a 32-bit register destination")
            rname, _, rbase = reg(ins, o[0])
            val = value(ins, o[1])
            if m == "add":
                body.append(f"    update_add(&{rbase}, {val});")
            elif m == "sub":
                body.append(f"    update_sub(&{rbase}, {val});")
            elif m == "xor":
                body.append(f"    {rbase} ^= {val};")
                body.append(f"    zf = ({rbase} == 0); sf = ((int32_t){rbase} < 0); cf = 0; of = 0;")
            elif m == "and":
                body.append(f"    {rbase} &= {val};")
                body.append(f"    zf = ({rbase} == 0); sf = ((int32_t){rbase} < 0); cf = 0; of = 0;")
            elif m == "or":
                body.append(f"    {rbase} |= {val};")
                body.append(f"    zf = ({rbase} == 0); sf = ((int32_t){rbase} < 0); cf = 0; of = 0;")

        elif m in ("test", "cmp"):
            widths = {op.size for op in o}
            if len(widths) != 1:
                raise RuntimeError(f"Unsupported mixed operand widths for {m}")
            width = o[0].size
            if width not in (1, 4):
                raise RuntimeError(f"Unsupported operand width {width} for {m}")
            if m == "cmp":
                fn = "update_cmp_8" if width == 1 else "update_cmp"
            else:
                fn = "update_test_8" if width == 1 else "update_test"
            body.append(f"    {fn}({value(ins, o[0])}, {value(ins, o[1])});")

        elif m in ("je", "jz", "jne", "jnz", "jg", "jge", "jl", "jle", "ja", "jnbe", "jae", "jnb", "jb", "jnae", "jbe", "jna", "jmp", "call"):
            if o[0].type != X86_OP_IMM:
                raise RuntimeError(f"Indirect {m} not supported")
            if ins.prefix[2]:
                raise RuntimeError(f"16-bit control flow is unsupported for {m}")
            if m in ("je", "jz"):
                body.append(f"    if (zf) goto {label(o[0].imm)};")
            elif m in ("jne", "jnz"):
                body.append(f"    if (!zf) goto {label(o[0].imm)};")
            elif m == "jg":
                body.append(f"    if ((sf == of) && !zf) goto {label(o[0].imm)};")
            elif m == "jge":
                body.append(f"    if (sf == of) goto {label(o[0].imm)};")
            elif m == "jl":
                body.append(f"    if (sf != of) goto {label(o[0].imm)};")
            elif m == "jle":
                body.append(f"    if ((sf != of) || zf) goto {label(o[0].imm)};")
            elif m in ("ja", "jnbe"):
                body.append(f"    if (!cf && !zf) goto {label(o[0].imm)};")
            elif m in ("jae", "jnb"):
                body.append(f"    if (!cf) goto {label(o[0].imm)};")
            elif m in ("jb", "jnae"):
                body.append(f"    if (cf) goto {label(o[0].imm)};")
            elif m in ("jbe", "jna"):
                body.append(f"    if (cf || zf) goto {label(o[0].imm)};")
            elif m == "jmp":
                body.append(f"    goto {label(o[0].imm)};")
            elif m == "call":
                ret = ins.address + ins.size
                label(ret)
                returns.add(ret)
                body.append(f"    push32(&esp, {ret}u);")
                body.append(f"    if (fault) return 1;")
                body.append(f"    goto {label(o[0].imm)};")

        elif m == "push":
            if o[0].size != 4:
                raise RuntimeError(f"Unsupported operand width {o[0].size} for push")
            body.append(f"    push32(&esp, {value(ins, o[0])});")

        elif m == "pop":
            if o[0].type != X86_OP_REG or o[0].size != 4:
                raise RuntimeError("Unsupported pop operand")
            rname, _, rbase = reg(ins, o[0])
            body.append("    target = read32(esp);")
            body.append("    if (fault) return 1;")
            body.append("    esp += 4;")
            body.append(f"    {rbase} = target;")

        elif m == "ret":
            if ins.prefix[2]:
                raise RuntimeError("16-bit RET is unsupported")
            cleanup = o[0].imm & 0xffff if o else 0
            body.append("    target = read32(esp);")
            body.append("    if (fault) return 1;")
            body.append(f"    esp += {4 + cleanup};")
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
static int zf, cf, sf, of;

static inline uint32_t read32(uint32_t a) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a]
        | ((uint32_t)memory[a+1] << 8)
        | ((uint32_t)memory[a+2] << 16)
        | ((uint32_t)memory[a+3] << 24);
}

static inline uint32_t read8(uint32_t a) {
    if (a > sizeof(memory) - 1) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a];
}

static inline void write32(uint32_t a, uint32_t v) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return;
    }
    for (unsigned i = 0; i < 4; i++)
        memory[a+i] = v >> (8*i);
}

static inline void push32(uint32_t *sp, uint32_t value) {
    uint32_t next = *sp - 4u;
    write32(next, value);
    if (!fault) *sp = next;
}

static inline void update_cmp(uint32_t v1, uint32_t v2) {
    uint32_t res = v1 - v2;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (v1 < v2);
    of = ((v1 ^ v2) & (v1 ^ res) & 0x80000000u) != 0;
}

static inline void update_cmp_8(uint32_t v1, uint32_t v2) {
    uint32_t a = v1 & 0xffu;
    uint32_t b = v2 & 0xffu;
    uint32_t res = (a - b) & 0xffu;
    zf = (res == 0);
    sf = ((res & 0x80u) != 0);
    cf = (a < b);
    of = (((a ^ b) & (a ^ res) & 0x80u) != 0);
}

static inline void update_test(uint32_t v1, uint32_t v2) {
    uint32_t res = v1 & v2;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = 0;
    of = 0;
}

static inline void update_test_8(uint32_t v1, uint32_t v2) {
    uint32_t res = (v1 & 0xffu) & (v2 & 0xffu);
    zf = (res == 0);
    sf = ((res & 0x80u) != 0);
    cf = 0;
    of = 0;
}

static inline void update_sub(uint32_t *r, uint32_t v) {
    uint32_t v1 = *r;
    uint32_t res = v1 - v;
    *r = res;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (v1 < v);
    of = ((v1 ^ v) & (v1 ^ res) & 0x80000000u) != 0;
}

static inline void update_add(uint32_t *r, uint32_t v) {
    uint32_t v1 = *r;
    uint32_t res = v1 + v;
    *r = res;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (res < v1);
    of = (~(v1 ^ v) & (v1 ^ res) & 0x80000000u) != 0;
}

int translated_probe(
    const uint32_t *values,
    unsigned count,
    uint32_t *result
) {
    uint32_t eax=0, ebx=0, ecx=0, edx=0;
    uint32_t esi=0, edi=0, ebp=0, esp=3840;
    uint32_t target=0;
    zf = 0; cf = 0; sf = 0; of = 0;

    if (count > 64 || !result || (count && !values)) return 1;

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

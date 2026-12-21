import struct

code = open("probe.bin", "rb").read()
i = 0
instructions = {}
targets = set()

while i < len(code):
    pc = i

    if code[i:i+4] == bytes.fromhex("8b442404"):
        statement = "eax = arg;"
        i += 4

    elif code[i:i+2] == bytes.fromhex("31d2"):
        statement = "edx = 0; zf = 1;"
        i += 2

    elif code[i:i+2] == bytes.fromhex("85c0"):
        statement = "zf = (eax == 0);"
        i += 2

    elif code[i:i+2] == bytes.fromhex("01c2"):
        statement = "edx += eax; zf = (edx == 0);"
        i += 2

    elif code[i] == 0x48:
        statement = "eax--; zf = (eax == 0);"
        i += 1

    elif code[i] in (0x74, 0x75):
        opcode = code[i]
        offset = struct.unpack("b", code[i+1:i+2])[0]
        target = i + 2 + offset
        targets.add(target)

        condition = "zf" if opcode == 0x74 else "!zf"
        statement = f"if ({condition}) goto L{target};"
        i += 2

    elif code[i:i+2] == bytes.fromhex("89d0"):
        statement = "eax = edx;"
        i += 2

    elif code[i] == 0xc3:
        statement = "return eax;"
        i += 1

    else:
        raise RuntimeError(
            f"Unsupported instruction at offset {i}"
        )

    instructions[pc] = statement

if not targets.issubset(instructions):
    raise RuntimeError("Invalid branch target")

output = [
    "#include <stdint.h>",
    "uint32_t translated_probe(uint32_t arg) {",
    "    uint32_t eax = 0, edx = 0;",
    "    int zf = 0;"
]

for pc, statement in instructions.items():
    if pc in targets:
        output.append(f"L{pc}:")
    output.append("    " + statement)

output.append("}")

open("translated.c", "w").write(
    "\n".join(output) + "\n"
)

print("Translation successful")
print("\n".join(output))

import struct

code = open("probe.bin", "rb").read()
i = 0

output = [
    "#include <stdint.h>",
    "uint32_t translated_probe(uint32_t arg) {",
    "    uint32_t eax = 0;"
]

while i < len(code):
    if code[i:i+4] == bytes.fromhex("8b442404"):
        output.append("    eax = arg;")
        i += 4

    elif code[i:i+2] == bytes.fromhex("6bc0"):
        value = struct.unpack("b", code[i+2:i+3])[0]
        output.append(f"    eax *= (uint32_t)({value});")
        i += 3

    elif code[i:i+2] == bytes.fromhex("83c0"):
        value = struct.unpack("b", code[i+2:i+3])[0]
        output.append(f"    eax += (uint32_t)({value});")
        i += 3

    elif code[i] == 0x35:
        value = struct.unpack("<I", code[i+1:i+5])[0]
        output.append(f"    eax ^= 0x{value:08x}u;")
        i += 5

    elif code[i] == 0xc3 and i == len(code)-1:
        output.append("    return eax;")
        i += 1
        break

    else:
        raise RuntimeError(f"Unsupported instruction at {i}")

else:
    raise RuntimeError("Missing return instruction")

output.append("}")
source = "\n".join(output) + "\n"

open("translated.c", "w").write(source)

print("Translation successful:")
print(source)

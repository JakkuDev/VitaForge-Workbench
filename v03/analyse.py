from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from elftools.elf.elffile import ELFFile

with open("probe.o", "rb") as f:
    elf = ELFFile(f)
    section = elf.get_section_by_name(".text")

    decoder = Cs(CS_ARCH_X86, CS_MODE_32)

    print("Architecture:", elf.get_machine_arch())
    print("Code size:", section.data_size, "bytes")
    print("\nDecoded instructions:\n")

    for instruction in decoder.disasm(
        section.data(), section["sh_addr"]
    ):
        print(
            f"{instruction.address:08x}: "
            f"{instruction.mnemonic:8s} "
            f"{instruction.op_str}"
        )

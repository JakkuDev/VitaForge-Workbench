.intel_syntax noprefix
.text
.global probe
probe:
    mov eax, DWORD PTR [esp + 4]
    imul eax, eax, 7
    add eax, 19
    xor eax, 0x13579bdf
    ret

# 16-bit operands are outside the supported width set (1 and 4 bytes).
.text
.globl probe
probe:
    cmp %ax, %bx
    test %ax, %bx
    pushw %ax
    popw %ax
    ret
.section .note.GNU-stack,"",@progbits

# Unsupported instructions must still fail translation with diagnostics.
.text
.globl probe
probe:
    notl %eax
    negl %eax
    ret
.section .note.GNU-stack,"",@progbits

# Indirect control flow must be rejected instead of being mis-translated.
.text
.globl probe
probe:
    call *%eax
    jmp *%eax
    ret
.section .note.GNU-stack,"",@progbits

.text
.globl probe
probe:
    call external_target
    ret
.section .note.GNU-stack,"",@progbits

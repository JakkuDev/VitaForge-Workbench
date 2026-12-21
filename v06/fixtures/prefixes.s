.text
.globl probe
probe:
    mov %fs:4(%eax), %eax
    mov %gs:4(%eax), %eax
    mov (%bx), %eax
    retw
    ret
.section .note.GNU-stack,"",@progbits

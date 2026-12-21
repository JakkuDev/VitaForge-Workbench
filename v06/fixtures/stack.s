.text
.globl probe
.type probe, @function
probe:
    mov 8(%esp), %ecx
    cmp $1, %ecx
    jne 1f
    mov %esp, %edx
    push %esp
    pop %eax
    sub %edx, %eax
    ret
1:
    cmp $2, %ecx
    jne 2f
    push $0x12345678
    push (%esp)
    pop %eax
    pop %edx
    xor %edx, %eax
    ret
2:
    cmp $3, %ecx
    jne 3f
    mov %esp, %edx
    push %esp
    pop %esp
    mov %esp, %eax
    sub %edx, %eax
    ret
3:
    cmp $4, %ecx
    jne 4f
    push $3
    push $2
    call cleanup
    pop %eax
    ret
cleanup:
    mov 4(%esp), %eax
    add 8(%esp), %eax
    ret $4
4:
    # Fault cases run only inside translated guest memory on the host.
    cmp $5, %ecx
    jne 5f
    mov $4093, %eax
    mov (%eax), %eax
    ret
5:
    cmp $6, %ecx
    jne 6f
    mov $4093, %eax
    movl $17, (%eax)
    ret
6:
    cmp $7, %ecx
    jne 7f
    mov $2, %esp
    push $42
    ret
7:
    cmp $8, %ecx
    jne 8f
    mov $4094, %esp
    pop %esp
    ret
8:
    cmp $9, %ecx
    jne 9f
    mov $4093, %esp
    ret
9:
    cmp $10, %ecx
    jne 10f
    mov $4092, %eax
    movl $42, (%eax)
    mov (%eax), %eax
    ret
10:
    mov $4096, %eax
    movb (%eax), %al
    ret
.size probe, .-probe
.section .note.GNU-stack,"",@progbits

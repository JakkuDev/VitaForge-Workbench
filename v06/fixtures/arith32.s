# 32-bit arithmetic/logical result and branch-mask fixture.
#
# values[0] = selector, values[1] = a, values[2] = b
# Selectors 0..4 return results for ADD/SUB/AND/OR/XOR (memory source b).
# Selectors 8..14 return a 10-bit branch mask after ADD/SUB/CMP/TEST/AND/OR/XOR
#   using register source b.
# Selectors 20..24 return results for fixed-immediate operations.
# Selectors 25..29 return branch masks for fixed-immediate flag operations.
.text
.globl probe
.type probe, @function

.macro FLAGBIT skip, bit
    \skip .Lskip_\@
    lea \bit(%edi), %edi
.Lskip_\@:
.endm

.macro FLAGMASK
    FLAGBIT jne, 1
    FLAGBIT je, 2
    FLAGBIT jae, 4
    FLAGBIT jb, 8
    FLAGBIT jbe, 16
    FLAGBIT ja, 32
    FLAGBIT jge, 64
    FLAGBIT jl, 128
    FLAGBIT jle, 256
    FLAGBIT jg, 512
.endm

probe:
    push %ebp
    push %ebx
    push %esi
    push %edi
    mov 20(%esp), %esi
    mov (%esi), %edx
    mov 4(%esi), %eax
    mov 8(%esi), %ebx

    cmp $0, %edx
    je .Lres_add
    cmp $1, %edx
    je .Lres_sub
    cmp $2, %edx
    je .Lres_and
    cmp $3, %edx
    je .Lres_or
    cmp $4, %edx
    je .Lres_xor
    cmp $8, %edx
    je .Lfl_add
    cmp $9, %edx
    je .Lfl_sub
    cmp $10, %edx
    je .Lfl_cmp
    cmp $11, %edx
    je .Lfl_test
    cmp $12, %edx
    je .Lfl_and
    cmp $13, %edx
    je .Lfl_or
    cmp $14, %edx
    je .Lfl_xor
    cmp $20, %edx
    je .Limm_add
    cmp $21, %edx
    je .Limm_sub
    cmp $22, %edx
    je .Limm_and
    cmp $23, %edx
    je .Limm_or
    cmp $24, %edx
    je .Limm_xor
    cmp $25, %edx
    je .Limm_fl_cmp
    cmp $26, %edx
    je .Limm_fl_test
    cmp $27, %edx
    je .Limm_fl_add
    cmp $28, %edx
    je .Limm_fl_sub
    cmp $29, %edx
    je .Limm_fl_and
    mov $0, %eax
    jmp .Ldone

.Lres_add:
    add 8(%esi), %eax
    jmp .Ldone
.Lres_sub:
    sub 8(%esi), %eax
    jmp .Ldone
.Lres_and:
    and 8(%esi), %eax
    jmp .Ldone
.Lres_or:
    or 8(%esi), %eax
    jmp .Ldone
.Lres_xor:
    xor 8(%esi), %eax
    jmp .Ldone

.Lfl_add:
    mov $0, %edi
    add %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_sub:
    mov $0, %edi
    sub %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_cmp:
    mov $0, %edi
    cmp %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_test:
    mov $0, %edi
    test %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_and:
    mov $0, %edi
    and %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_or:
    mov $0, %edi
    or %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Lfl_xor:
    mov $0, %edi
    xor %ebx, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone

.Limm_add:
    add $0x7fffffff, %eax
    jmp .Ldone
.Limm_sub:
    sub $0xffffffff, %eax
    jmp .Ldone
.Limm_and:
    and $0xffff0000, %eax
    jmp .Ldone
.Limm_or:
    or $0x80000000, %eax
    jmp .Ldone
.Limm_xor:
    xor $0xffffffff, %eax
    jmp .Ldone

.Limm_fl_cmp:
    mov $0, %edi
    cmp $0x7fffffff, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Limm_fl_test:
    mov $0, %edi
    test $0x80000000, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Limm_fl_add:
    mov $0, %edi
    add $0xffffffff, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Limm_fl_sub:
    mov $0, %edi
    sub $0x80000000, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone
.Limm_fl_and:
    mov $0, %edi
    and $0xffff0000, %eax
    FLAGMASK
    mov %edi, %eax
    jmp .Ldone

.Ldone:
    pop %edi
    pop %esi
    pop %ebx
    pop %ebp
    ret
.size probe, .-probe
.section .note.GNU-stack,"",@progbits

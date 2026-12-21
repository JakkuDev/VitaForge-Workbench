# 8-bit CMP/TEST flag fixture.
#
# Each input word supplies two bytes: DL (low byte) and DH (second byte).
# The result is a bitmask of every supported conditional jump evaluated after
# an 8-bit CMP or TEST. The C reference in suite_flags.c is the expected value.
.text
.globl probe
.type probe, @function
probe:
    push %ebp
    push %ebx
    push %esi
    push %edi
    mov 20(%esp), %esi
    mov 24(%esp), %ebp
    xor %eax, %eax
    xor %edi, %edi
.Lloop:
    cmp %ebp, %edi
    jae .Ldone
    mov (%esi,%edi,4), %edx

    # CMP DL, DH: unsigned conditions.
    cmp %dh, %dl
    jbe .Lskip_ja
    or $1, %eax
.Lskip_ja:
    cmp %dh, %dl
    jb .Lskip_jae
    or $2, %eax
.Lskip_jae:
    cmp %dh, %dl
    jae .Lskip_jb
    or $4, %eax
.Lskip_jb:
    cmp %dh, %dl
    ja .Lskip_jbe
    or $8, %eax
.Lskip_jbe:
    cmp %dh, %dl
    jne .Lskip_je
    or $16, %eax
.Lskip_je:
    cmp %dh, %dl
    je .Lskip_jne
    or $32, %eax
.Lskip_jne:

    # CMP DL, DH: signed conditions (exercise 8-bit SF/OF).
    cmp %dh, %dl
    jle .Lskip_jg
    or $64, %eax
.Lskip_jg:
    cmp %dh, %dl
    jl .Lskip_jge
    or $128, %eax
.Lskip_jge:
    cmp %dh, %dl
    jge .Lskip_jl
    or $256, %eax
.Lskip_jl:
    cmp %dh, %dl
    jg .Lskip_jle
    or $512, %eax
.Lskip_jle:

    # TEST DL, DH: zero and sign conditions.
    test %dh, %dl
    jne .Lskip_tje
    or $1024, %eax
.Lskip_tje:
    test %dh, %dl
    je .Lskip_tjne
    or $2048, %eax
.Lskip_tjne:
    test %dh, %dl
    jge .Lskip_tjl
    or $4096, %eax
.Lskip_tjl:
    test %dh, %dl
    jl .Lskip_tjge
    or $8192, %eax
.Lskip_tjge:

    # TEST $0x80, DL: zero and sign conditions with a byte immediate.
    test $0x80, %dl
    jne .Lskip_tije
    or $16384, %eax
.Lskip_tije:
    test $0x80, %dl
    je .Lskip_tijne
    or $32768, %eax
.Lskip_tijne:
    test $0x80, %dl
    jge .Lskip_tijl
    or $65536, %eax
.Lskip_tijl:
    test $0x80, %dl
    jl .Lskip_tijge
    or $131072, %eax
.Lskip_tijge:

    add $1, %edi
    jmp .Lloop
.Ldone:
    pop %edi
    pop %esi
    pop %ebx
    pop %ebp
    ret
.size probe, .-probe
.section .note.GNU-stack,"",@progbits

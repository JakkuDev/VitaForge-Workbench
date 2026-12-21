.intel_syntax noprefix
.text
.global probe

probe:
    mov eax, DWORD PTR [esp + 4]
    xor edx, edx
    test eax, eax
    jz done

loop:
    add edx, eax
    dec eax
    jnz loop

done:
    mov eax, edx
    ret

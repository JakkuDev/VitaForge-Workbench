# Low-byte and high-byte register extraction / insertion fixture.
#
# values[0] = mode, values[1] = a, values[2] = b
# Mode 0: build ECX low/high bytes from AL/AH, return ECX.
# Mode 1: build EDX low/high bytes from BL/BH, return EDX.
# Mode 2: read CL/CH back into DL/DH, return EDX.
# Mode 3: overwrite AL/AH from BL/BH, preserving upper 16 bits of EAX.
# Mode 4: move AH to AL.
# Mode 5: move AL to AH.
.text
.globl probe
.type probe, @function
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
    je .Lm0
    cmp $1, %edx
    je .Lm1
    cmp $2, %edx
    je .Lm2
    cmp $3, %edx
    je .Lm3
    cmp $4, %edx
    je .Lm4
    cmp $5, %edx
    je .Lm5
    mov $0, %eax
    jmp .Ldone

.Lm0:
    mov $0, %ecx
    mov %al, %cl
    mov %ah, %ch
    mov %ecx, %eax
    jmp .Ldone
.Lm1:
    mov $0, %edx
    mov %bl, %dl
    mov %bh, %dh
    mov %edx, %eax
    jmp .Ldone
.Lm2:
    mov $0, %ecx
    mov %al, %cl
    mov %ah, %ch
    mov $0, %edx
    mov %cl, %dl
    mov %ch, %dh
    mov %edx, %eax
    jmp .Ldone
.Lm3:
    mov %bl, %al
    mov %bh, %ah
    jmp .Ldone
.Lm4:
    mov %ah, %al
    jmp .Ldone
.Lm5:
    mov %al, %ah
    jmp .Ldone

.Ldone:
    pop %edi
    pop %esi
    pop %ebx
    pop %ebp
    ret
.size probe, .-probe
.section .note.GNU-stack,"",@progbits

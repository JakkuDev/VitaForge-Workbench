# Unsupported flag-dependent instructions must be explicitly rejected.
.text
.globl probe
probe:
    js .Ltarget
    jns .Ltarget
    jo .Ltarget
    jno .Ltarget
    jp .Ltarget
    jnp .Ltarget
    setne %al
    cmove %eax, %ebx
    adcl $1, %eax
    sbbl $1, %eax
    incl %eax
    decl %eax
    negl %eax
    shll $1, %eax
    sarl $1, %eax
    pushfl
    popfl
.Ltarget:
    ret
.section .note.GNU-stack,"",@progbits

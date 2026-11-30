.section .text
.global _start
.type _start,@function
_start:
    xor %ebp,%ebp
    mov (%rsp), %rdi
    lea 8(%rsp), %rsi
    and $-16, %rsp
    call run_pilot
    mov %eax, %edi
    mov $60, %eax
    syscall
    ud2
.size _start,.-_start
.section .note.GNU-stack,"",@progbits

SAMPLES = {
 "BASIC: sum & factorial (GOTO loops)": ("basic", """10 REM SUM AND FACTORIAL WITH SPAGHETTI JUMPS
20 INPUT N
30 LET S = 0
40 LET F = 1
50 LET I = 1
55 LET TMP = 99
60 LET S = S + I
70 LET F = F * I
80 LET I = I + 1
90 IF I <= N THEN GOTO 60
100 IF N < 0 THEN GOTO 130
110 PRINT "SUM="; S; " FACT="; F; " K="; 2 * 3 + 4
120 GOTO 140
130 PRINT "NEGATIVE"
140 END
"""),
 "BASIC: primality with GOSUB": ("basic", """10 REM PRIMALITY VIA SUBROUTINE (cannot be fully structured)
20 INPUT N
30 LET R = 1
35 LET Z = 5 * 5
40 GOSUB 100
50 IF R = 1 THEN PRINT N; " IS PRIME" ELSE PRINT N; " IS NOT PRIME"
60 END
100 REM SUBROUTINE: R=1 IF N IS PRIME
110 IF N < 2 THEN LET R = 0 : RETURN
120 LET D = 2
130 IF D * D > N THEN RETURN
140 IF N MOD D = 0 THEN LET R = 0 : RETURN
150 LET D = D + 1
160 GOTO 130
"""),
 "BASIC: bubble sort (arrays, FOR/NEXT)": ("basic", """10 DIM A(10)
20 INPUT N
30 FOR I = 1 TO N
40 INPUT A(I)
50 NEXT I
60 FOR I = 1 TO N - 1
70 FOR J = 1 TO N - I
80 IF A(J) > A(J + 1) THEN LET T = A(J) : LET A(J) = A(J + 1) : LET A(J + 1) = T
90 NEXT J
100 NEXT I
110 FOR I = 1 TO N
120 PRINT A(I);
130 PRINT " ";
140 NEXT I
150 PRINT
"""),
 "C: gcd, fib, printf/scanf": ("c", """#include <stdio.h>
#define LIMIT 20

int gcd(int a, int b) {
    while (b != 0) {
        int t = a % b;
        a = b;
        b = t;
    }
    return a;
}

int fib(int n) {
    if (n < 2) return n;
    return fib(n - 1) + fib(n - 2);
}

int main(void) {
    int a, b, i;
    int unused = 42;
    scanf("%d %d", &a, &b);
    printf("gcd(%d, %d) = %d\\n", a, b, gcd(a, b));
    for (i = 0; i < 10; i++) {
        printf("%d ", fib(i + 2 * 3 - 6));
    }
    printf("\\n");
    double avg = (a + b) / 2;
    printf("avg=%.2f limit=%d\\n", avg, LIMIT);
    return 0;
}
"""),
 "C: sieve with arrays and do-while": ("c", """#include <stdio.h>
int main() {
    int sieve[60];
    int n, i, j, count = 0;
    scanf("%d", &n);
    if (n > 59) n = 59;
    for (i = 0; i <= 59; i++) sieve[i] = 1;
    for (i = 2; i * i <= n; i++) {
        if (sieve[i]) {
            for (j = i * i; j <= n; j += i) sieve[j] = 0;
        }
    }
    i = 2;
    do {
        if (i <= n && sieve[i]) { printf("%d ", i); count++; }
        i++;
    } while (i <= n);
    printf("\\ncount=%d\\n", count);
    return 0;
}
"""),
}

#include <stdio.h>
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
    printf("gcd(%d, %d) = %d\n", a, b, gcd(a, b));
    for (i = 0; i < 10; i++) {
        printf("%d ", fib(i + 2 * 3 - 6));
    }
    printf("\n");
    double avg = (a + b) / 2;
    printf("avg=%.2f limit=%d\n", avg, LIMIT);
    return 0;
}
